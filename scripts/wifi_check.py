#!/usr/bin/env python3
"""Real router-path verification; no router or upstream network settings changed."""
import asyncio,hmac,json,subprocess,time
from datetime import datetime,timezone
from aiohttp import ClientSession,web,ClientError
from bridge.main import load_config,DEFAULT_CONFIG,ROOT,device_api,private_write
import yaml

async def wait_device(c,predicate,seconds=35):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        try:
            v=await device_api(c)
            if not v['status_stale'] and predicate(v['status']):return v
        except ClientError:pass
        await asyncio.sleep(.3)
    raise TimeoutError('Device condition not reached')

async def main():
    c=load_config(DEFAULT_CONFIG);settings=yaml.safe_load((ROOT/'.local/wifi.private.yaml').read_text())
    report={'timestamp':datetime.now(timezone.utc).isoformat()}
    initial=await wait_device(c,lambda s:s['transport']=='wifi' and s['monitor_connected'])
    report['initial']=initial
    headers={'Authorization':'Bearer '+c['wifi_token']};base=f"http://{c['wifi_bind']}:{c.get('wifi_port',8766)}"
    async with ClientSession() as client:
        assert (await client.get(base+'/api/v1/device-state')).status==401
        for token in (c['device_token'],c['ingest_token']):
            assert (await client.get(base+'/api/v1/device-state',headers={'Authorization':'Bearer '+token})).status==401
        for path in ('/internal/events','/api/v1/device/command','/api/v1/device'):
            assert (await client.post(base+path,json={},headers=headers)).status==404
    report['lan_endpoint_isolation']=True
    await device_api(c,{'op':'usb_delivery','duration_ms':25000})
    await asyncio.sleep(3);before=await device_api(c)
    await asyncio.sleep(12);after=await device_api(c)
    a,b=before['status'],after['status']
    assert a['usb_snapshot_count']==b['usb_snapshot_count'] and b['usb_age_ms']>10000
    assert b['wifi_snapshot_count']>a['wifi_snapshot_count']+2 and b['transport']=='wifi' and b['monitor_connected']
    report['wifi_without_usb_delivery']={'before':before,'after':after}
    await device_api(c,{'op':'usb_delivery','duration_ms':0})
    print('Wi-Fi-only delivery and isolated authentication passed',flush=True)
    try:
        bad=dict(settings,op='wifi_configure',token='wrong-device-token-'+'x'*32)
        assert (await device_api(c,bad))['ok']
        rejected=await wait_device(c,lambda s:s['wifi']['http_status']==401 and s['transport']=='usb',45)
        report['wrong_token_usb_fallback']=rejected
    finally:await device_api(c,dict(settings,op='wifi_configure'))
    report['token_recovery']=await wait_device(c,lambda s:s['transport']=='wifi')
    print('Wrong-token fallback and Wi-Fi recovery passed',flush=True)
    try:
        bad=dict(settings,op='wifi_configure',password='incorrect-test-password')
        assert (await device_api(c,bad))['ok']
        rejected=await wait_device(c,lambda s:not s['wifi']['associated'] and s['transport']=='usb',35)
        report['wrong_credentials_usb_fallback']=rejected
    finally:await device_api(c,dict(settings,op='wifi_configure'))
    report['credential_recovery']=await wait_device(c,lambda s:s['transport']=='wifi',45)
    print('Wrong-credential fallback and recovery passed',flush=True)
    saved=dict(c)
    try:
        c['wifi_bind']=None;private_write(DEFAULT_CONFIG,yaml.safe_dump(c))
        subprocess.run(['systemctl','--user','restart','codex-buddy.service'],check=True)
        report['listener_loss_fallback']=await wait_device(c,lambda s:s['transport']=='usb' and s['monitor_connected'])
    finally:
        private_write(DEFAULT_CONFIG,yaml.safe_dump(saved));c=saved
        subprocess.run(['systemctl','--user','restart','codex-buddy.service'],check=True)
    report['listener_recovery']=await wait_device(c,lambda s:s['transport']=='wifi' and s['monitor_connected'])
    print('Listener restart fallback/recovery passed',flush=True)
    # Standalone production Wi-Fi app, real monitor, no USB snapshot/time sender.
    from bridge.status_api import wifi_application
    from bridge.session_manager import SessionManager,Record
    from bridge.codex_monitor import monitor
    from bridge.weekly_usage import monitor_usage
    from bridge.device import SerialLink,find_port
    subprocess.run(['systemctl','--user','stop','codex-buddy.service'],check=True)
    m=SessionManager();tasks=[];runner=None;link=None;malformed=[False]
    @web.middleware
    async def faults(request,handler):
        if malformed[0] and hmac.compare_digest(request.headers.get('Authorization',''),headers['Authorization']):
            return web.Response(text='{bad',content_type='application/json')
        return await handler(request)
    try:
        app=wifi_application(m,c);app.middlewares.append(faults)
        runner=web.AppRunner(app,access_log=None);await runner.setup()
        await web.TCPSite(runner,c['wifi_bind'],c.get('wifi_port',8766)).start()
        tasks=[asyncio.create_task(monitor(m,c['codex_socket'])),asyncio.create_task(monitor_usage(m,c['codex_socket']))]
        subprocess.run([str(ROOT/'.venv/bin/esptool'),'--chip','esp32c3','--port',find_port(c),'run'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        await asyncio.sleep(1);link=SerialLink(find_port(c)).open()
        async def wait_serial(predicate,seconds=35):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                v=await asyncio.to_thread(link.request,{'op':'status'})
                if predicate(v):return v
                await asyncio.sleep(.3)
            raise TimeoutError('Wi-Fi-only boot state not reached')
        boot=await wait_serial(lambda s:s['transport']=='wifi' and s['monitor_connected'] and s['clock_synced'])
        assert boot['usb_snapshot_count']==0 and boot['clock_source']=='wifi' and abs(boot['epoch']-time.time())<3
        report['boot_without_usb_clock_or_data']=boot
        print('Actual MCU reboot recovered Wi-Fi, clock and real Codex data without USB delivery',flush=True)
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True);tasks=[]
        m.update_runtime([Record(f'{i:03}','completed') for i in range(100)])
        seen=set();deadline=time.monotonic()+32
        while time.monotonic()<deadline and len(seen)<5:
            m.update_runtime(list(m.records.values()))
            s=await asyncio.to_thread(link.request,{'op':'status'})
            if s['total_sessions']==100:seen.add(s['page'])
            await asyncio.sleep(.3)
        assert seen==set(range(5));report['wifi_100_session_pages']=sorted(seen)
        # Refresh test snapshot while malformed packets must not revive it.
        before=await asyncio.to_thread(link.request,{'op':'status'});malformed[0]=True
        offline=await wait_serial(lambda s:s['transport']=='none' and s['state']=='unknown',20)
        assert offline['clock_synced'] and offline['epoch']>before['epoch']
        report['malformed_and_no_sources']=offline
        malformed[0]=False
        m.update_runtime([Record('a','waiting_input',attention=frozenset({'question'}))])
        report['malformed_recovery']=await wait_serial(lambda s:s['transport']=='wifi' and s['attention']=='question')
        print('Wi-Fi pagination, malformed-data expiry and recovery passed',flush=True)
    finally:
        if link:link.close()
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        if runner:await runner.cleanup()
        m.close();subprocess.run(['systemctl','--user','start','codex-buddy.service'],check=True)
    report['final']=await wait_device(c,lambda s:s['transport']=='wifi' and s['monitor_connected'])
    (ROOT/'docs/wifi-hardware-results.json').write_text(json.dumps(report,indent=2)+'\n')
    print('All real Wi-Fi checks passed; live service restored',flush=True)

if __name__=='__main__':asyncio.run(main())
