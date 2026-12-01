#!/usr/bin/env python3
"""Real LCD/backlight schedule acceptance. Changes MCU time, never PC time."""
import asyncio,hashlib,json,subprocess,time
from datetime import datetime,timezone,timedelta
from aiohttp import web
from bridge.main import ROOT,DEFAULT_CONFIG,load_config
from bridge.device import SerialLink,find_port
from bridge.session_manager import SessionManager,Record
from bridge.ota import OtaManager
from bridge.status_api import wifi_application

async def main(only_timezone=False):
    c=load_config(DEFAULT_CONFIG);m=SessionManager();ota=OtaManager(c);runner=None;link=None;refresh=None
    report={'timestamp':datetime.now(timezone.utc).isoformat()};control={'online':True,'epoch':int(time.time()),'at':time.monotonic(),'state':'completed','attention':set(),'timezone':'SGT-8'}
    production=(ROOT/'firmware/.pio/build/buddy/firmware.bin').read_bytes();failure=(ROOT/'firmware/.pio/build/ota_failure_test/firmware.bin').read_bytes()
    report['production_sha256']=hashlib.sha256(production).hexdigest()
    subprocess.run(['systemctl','--user','stop','codex-buddy-soak.service'],capture_output=True)
    subprocess.run(['systemctl','--user','stop','codex-buddy.service'],check=True)
    @web.middleware
    async def clock_source(request,handler):
        if request.path=='/api/v1/device-state':
            if not control['online']:return web.Response(status=503)
            response=await handler(request);body=json.loads(response.body)
            body['epoch']=control['epoch']+int(time.monotonic()-control['at']);body['timezone']=control['timezone']
            return web.json_response(body,headers={'Cache-Control':'no-store'})
        return await handler(request)
    async def records():
        while True:
            m.update_runtime([Record('schedule-fixture',control['state'],attention=frozenset(control['attention']))])
            await asyncio.sleep(.3)
    async def request(value):
        nonlocal link
        if link is None:link=SerialLink(find_port(c)).open()
        return await asyncio.to_thread(link.request,value)
    async def wait(predicate,seconds=35):
        nonlocal link
        until=time.monotonic()+seconds;last=None
        while time.monotonic()<until:
            try:
                last=await request({'op':'status'})
                if predicate(last):return last
            except (OSError,ConnectionError,TimeoutError):
                if link:link.close();link=None
            await asyncio.sleep(.15)
        raise TimeoutError('Schedule condition not reached: '+str(last))
    async def reset():
        nonlocal link
        if link:link.close();link=None
        await asyncio.to_thread(subprocess.run,[str(ROOT/'.venv/bin/esptool'),'--chip','esp32c3','--port',find_port(c),'run'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    async def clock(hour,minute,second=0):
        sg=timezone(timedelta(hours=8));day=datetime.now(sg).replace(hour=hour,minute=minute,second=second,microsecond=0)
        control.update(epoch=int(day.timestamp()),at=time.monotonic())
        assert (await request({'op':'time_sync','epoch':control['epoch']}))['ok']
    async def off(reason=None,seconds=35):
        return await wait(lambda s:not s['display']['awake'] and s['backlight_duty']==0 and (reason is None or s['display']['reason']==reason),seconds)
    async def on(reason=None,seconds=35):
        return await wait(lambda s:s['display']['awake'] and s['backlight_duty']>0 and (reason is None or s['display']['reason']==reason),seconds)
    original=None
    try:
        app=wifi_application(m,c,ota=ota);app.middlewares.append(clock_source)
        runner=web.AppRunner(app,access_log=None);await runner.setup();await web.TCPSite(runner,c['wifi_bind'],c.get('wifi_port',8766)).start()
        refresh=asyncio.create_task(records())
        original=await wait(lambda s:s.get('firmware')=='codex-buddy-0.8.0' and s['state']=='completed' and s['transport']=='wifi')
        # The previously live session can legitimately leave a 15-second completion hold.
        await asyncio.sleep(15.2)
        assert (await request({'op':'configure','schedule_enabled':True,'quiet_start':'18:15','quiet_end':'09:00'}))['ok']
        for bad in ({'quiet_start':'25:00'},{'quiet_end':'18:15'},{'schedule_enabled':1}):
            assert not (await request(dict(bad,op='configure')))['ok']
        if only_timezone:
            await clock(23,0);await off('quiet_hours')
            control['timezone']='UTC0';assert (await request({'op':'configure','timezone':'UTC0'}))['ok']
            utc=await on('daytime');assert utc['clock'].endswith('15:00')
            control['timezone']='SGT-8';assert (await request({'op':'configure','timezone':'SGT-8'}))['ok']
            sg=await off('quiet_hours');assert sg['clock'].endswith('23:00')
            path=ROOT/'docs/schedule-hardware-results.json';data=json.loads(path.read_text())
            data['timezone_changes']={'utc':utc,'singapore':sg};path.write_text(json.dumps(data,indent=2)+'\n')
            print('Timezone changes immediately re-evaluated the display schedule',flush=True);return
        await clock(18,14,58);report['before_1815']=await on('daytime');report['at_1815']=await off('quiet_hours',8)
        await wait(lambda s:s['fps']==0 and not s['display']['awake'],4)
        await clock(23,0);control['state']='working';report['working_wake']=await on('activity')
        for kind in ('question','approval'):
            control.update(state='waiting_input',attention={kind})
            report[kind+'_wake']=await wait(lambda s:s['attention']==kind and s['display']['awake'] and s['backlight_duty']>0)
        control.update(state='completed',attention=set());report['completion_hold']=await on('completion')
        await asyncio.sleep(5);assert (await request({'op':'status'}))['display']['awake']
        report['after_completion']=await off('quiet_hours',18)
        print('18:15 cutoff, activity/attention wake, completion window and zero backlight passed',flush=True)
        # Loss of fresh status never leaves a stale work override active.
        control['state']='working';await on('activity');control['online']=False
        report['stale_work_sleeps']=await off('quiet_hours',20)
        await clock(8,59,58);report['offline_before_0900']=await off('quiet_hours');report['offline_at_0900']=await on('daytime',8)
        assert report['offline_at_0900']['transport']=='none' and report['offline_at_0900']['state']=='unknown'
        before=await request({'op':'status'});await asyncio.sleep(5);after=await request({'op':'status'})
        assert 4<=after['epoch']-before['epoch']<=7;report['offline_clock_holdover']={'before':before['epoch'],'after':after['epoch']}
        await clock(18,14,58);await on('daytime');report['offline_at_1815']=await off('quiet_hours',8)
        print('Offline morning wake, evening sleep and local clock holdover passed',flush=True)
        await reset();report['unsynchronized_boot']=await off('unknown_time',25)
        assert not report['unsynchronized_boot']['display']['time_valid'] and report['unsynchronized_boot']['rendered_frame']
        control['state']='working';m.update_runtime([Record('schedule-fixture','working')])
        assert (await request({'op':'snapshot','snapshot':m.snapshot()}))['ok']
        report['activity_without_time']=await on('activity');assert not report['activity_without_time']['display']['time_valid']
        report['unsynchronized_expiry']=await off('unknown_time',18)
        # Changing brightness while asleep must not light the backlight.
        assert (await request({'op':'configure','brightness':100,'quiet_start':'20:30','quiet_end':'08:00'}))['ok']
        s=await off('unknown_time');assert s['brightness']==100
        await reset();persisted=await off('unknown_time');assert persisted['brightness']==100 and persisted['display']['quiet_start']=='20:30'
        report['persisted_settings']=persisted
        assert (await request({'op':'configure','schedule_enabled':False}))['ok'];await on('schedule_disabled')
        assert (await request({'op':'configure','schedule_enabled':True,'quiet_start':'18:15','quiet_end':'09:00','brightness':original['brightness']}))['ok']
        await off('unknown_time');print('Unsynchronized boot, activity override, persistence and dark brightness changes passed',flush=True)
        # Keep bridge replies valid with a nighttime clock and no active work.
        control.update(state='completed',attention=set(),online=True);await clock(23,0)
        asleep=await off('quiet_hours');old_slot=asleep['ota']['slot']
        offer=ota.publish(production);seq=offer['sequence']
        installed=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='verified' and s['ota']['slot']!=old_slot,100)
        assert not installed['display']['awake'] and installed['backlight_duty']==0 and installed['rendered_frame'];report['ota_while_dark']=installed
        offer=ota.publish(failure);seq=offer['sequence']
        rolled=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='rolled_back',100)
        assert rolled['ota']['slot']==installed['ota']['slot'] and not rolled['display']['awake'] and rolled['backlight_duty']==0;report['rollback_while_dark']=rolled
        offer=ota.publish(production);seq=offer['sequence']
        final=await wait(lambda s:s['ota']['sequence']==seq and s['ota']['state']=='verified',100)
        assert final['backlight_duty']==0;report['final_dark_install']=final
        print('OTA verification and automatic rollback both passed while the backlight stayed off',flush=True)
        (ROOT/'docs/schedule-hardware-results.json').write_text(json.dumps(report,indent=2)+'\n')
    finally:
        if link:
            try:
                settings={'op':'configure','timezone':c.get('timezone','SGT-8'),'schedule_enabled':True,'quiet_start':'18:15','quiet_end':'09:00','brightness':original['brightness'] if original else 180}
                await request(settings);await request({'op':'time_sync','epoch':int(time.time())})
            except (OSError,ConnectionError,TimeoutError):pass
            link.close()
        if refresh:refresh.cancel();await asyncio.gather(refresh,return_exceptions=True)
        if runner:await runner.cleanup()
        m.close();subprocess.run(['systemctl','--user','start','codex-buddy.service'],check=True)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--timezone-only',action='store_true');args=parser.parse_args()
    asyncio.run(main(args.timezone_only))
