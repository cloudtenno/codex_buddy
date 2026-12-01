#!/usr/bin/env python3
"""Real-board OTA acceptance through the production pull routes, no USB snapshots."""
import asyncio,hashlib,hmac,json,subprocess,time
from datetime import datetime,timezone
import yaml
from aiohttp import web
from bridge.main import ROOT,DEFAULT_CONFIG,load_config
from bridge.device import SerialLink,find_port
from bridge.session_manager import SessionManager
from bridge.codex_monitor import monitor
from bridge.weekly_usage import monitor_usage
from bridge.ota import OtaManager
from bridge.status_api import wifi_application

async def main():
    c=load_config(DEFAULT_CONFIG);ota=OtaManager(c);m=SessionManager();runner=None;link=None;tasks=[];fault={'interrupt':False}
    production=(ROOT/'firmware/.pio/build/buddy/firmware.bin').read_bytes()
    failure=(ROOT/'firmware/.pio/build/ota_failure_test/firmware.bin').read_bytes()
    report={'timestamp':datetime.now(timezone.utc).isoformat(),'production_sha256':hashlib.sha256(production).hexdigest()}
    subprocess.run(['systemctl','--user','stop','codex-buddy.service'],check=True)
    @web.middleware
    async def faults(request,handler):
        if fault['interrupt'] and request.path.startswith('/api/v1/ota/image/'):
            response=web.StreamResponse(headers={'Content-Length':str(len(production))})
            await response.prepare(request);await response.write(production[:2048]);request.transport.close();return response
        return await handler(request)
    async def status():
        nonlocal link
        try:
            if link is None:link=SerialLink(find_port(c)).open()
            return await asyncio.to_thread(link.request,{'op':'status'})
        except (OSError,ConnectionError,TimeoutError):
            if link:link.close();link=None
            return None
    async def wait(predicate,seconds=45):
        end=time.monotonic()+seconds;last=None
        while time.monotonic()<end:
            last=await status()
            if last and predicate(last):return last
            await asyncio.sleep(.4)
        raise TimeoutError('Board condition not reached: '+str(last))
    def sign_offer(manifest):
        manifest['payload']=f"buddy-ota-v1\nesp32-2424s012n-i\n{manifest['sequence']}\n{manifest['version']}\n{manifest['size']}\n{manifest['sha256']}"
        manifest['mac']=hmac.new(ota.key,manifest['payload'].encode(),hashlib.sha256).hexdigest()
    try:
        app=wifi_application(m,c,ota=ota);app.middlewares.append(faults)
        runner=web.AppRunner(app,access_log=None);await runner.setup()
        await web.TCPSite(runner,c['wifi_bind'],c.get('wifi_port',8766)).start()
        tasks=[asyncio.create_task(monitor(m,c['codex_socket'])),asyncio.create_task(monitor_usage(m,c['codex_socket']))]
        initial=await wait(lambda s:s['transport']=='wifi' and s['monitor_connected']);report['initial']=initial
        start_sequence=initial['ota']['sequence']
        # A tampered signature cannot advance device replay state or reboot it.
        offer=ota.publish(production);offer['mac']='0'*64
        await asyncio.sleep(7);s=await status();assert s['ota']['sequence']==start_sequence
        assert s['uptime_ms']>initial['uptime_ms'];report['bad_signature_rejected']=True
        offer=ota.publish(production);offer['size']=0x1f0001;sign_offer(offer)
        await asyncio.sleep(7);s=await status();assert s['ota']['sequence']==start_sequence;report['oversize_rejected']=True
        # A correctly authenticated manifest cannot bypass whole-image SHA validation.
        offer=ota.publish(production);offer['sha256']='0'*64;sign_offer(offer);seq=offer['sequence']
        failed=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='failed',100)
        assert failed['ota']['slot']==initial['ota']['slot'];report['bad_hash']=failed
        # A later reset must not relabel the failed attempt as a verified install.
        if link:link.close();link=None
        await asyncio.to_thread(subprocess.run,[str(ROOT/'.venv/bin/esptool'),'--chip','esp32c3','--port',find_port(c),'run'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        rebooted=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='failed' and s['transport']=='wifi',35)
        report['failed_attempt_survives_reboot']=rebooted
        print('Invalid signature, oversize and image-hash rejection passed',flush=True)
        fault['interrupt']=True;offer=ota.publish(production);seq=offer['sequence']
        failed=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='failed',40)
        assert failed['ota']['slot']==initial['ota']['slot'];report['interrupted_download']=failed;fault['interrupt']=False
        print('Interrupted download kept current firmware bootable',flush=True)
        offer=ota.publish(production);seq=offer['sequence'];old_slot=initial['ota']['slot']
        updated=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='verified' and s['ota']['slot']!=old_slot and s['monitor_connected'],100)
        assert updated['usb_snapshot_count']==0 and updated['clock_source']=='wifi' and updated['wifi_icon'] and updated['clock_synced']
        report['wifi_only_ota']=updated
        assert ota.telemetry.get('ota_sequence')==seq and ota.telemetry.get('ota_state')=='verified'
        print('Real OTA changed slots and recovered real Codex + clock without USB data delivery',flush=True)
        # Replaying the same signed manifest must not reboot the newly installed app.
        ota.pending=offer;ota.published_at=time.time();ota.image=production
        await asyncio.sleep(7);s=await status();assert s['uptime_ms']>updated['uptime_ms'] and s['ota']['slot']==updated['ota']['slot']
        report['replay_rejected']=True
        offer=ota.publish(failure);seq=offer['sequence']
        rolled=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='rolled_back' and s['monitor_connected'],110)
        assert rolled['ota']['slot']==updated['ota']['slot'];report['rollback']=rolled
        print('Controlled failed boot verification rolled back automatically',flush=True)
        offer=ota.publish(production);seq=offer['sequence']
        restored=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='verified' and s['ota']['slot']!=rolled['ota']['slot'] and s['monitor_connected'],100)
        report['final_wireless_restore']=restored
        # Loss of authenticated Wi-Fi traffic hides the icon; restore private settings.
        settings=yaml.safe_load((ROOT/'.local/wifi.private.yaml').read_text())
        try:
            await asyncio.to_thread(link.request,dict(settings,op='wifi_configure',token='wrong-test-token-'+'x'*32))
            hidden=await wait(lambda s:not s['wifi_icon'] and s['transport']=='none',25)
            assert hidden['state']=='unknown';report['icon_hides_offline']=True
        finally:
            if link:await asyncio.to_thread(link.request,dict(settings,op='wifi_configure'))
        report['final']=await wait(lambda s:s['transport']=='wifi' and s['wifi_icon'] and s['monitor_connected'])
        (ROOT/'docs/ota-hardware-results.json').write_text(json.dumps(report,indent=2)+'\n')
        print('Wi-Fi icon loss/recovery passed; production firmware restored',flush=True)
    finally:
        if link:link.close()
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        if runner:await runner.cleanup()
        m.close();subprocess.run(['systemctl','--user','start','codex-buddy.service'],check=True)

if __name__=='__main__':asyncio.run(main())
