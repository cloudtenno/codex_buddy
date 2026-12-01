#!/usr/bin/env python3
"""MCU workload fixtures and natural personality timing; restores the USB owner."""
import asyncio
from datetime import datetime, timezone
import json
import subprocess
import time
from bridge.device import SerialLink,find_port
from bridge.main import load_config,DEFAULT_CONFIG,ROOT
from bridge.codex_monitor import Rpc,collect
from bridge.session_manager import SessionManager,Record

async def main():
    config=load_config(DEFAULT_CONFIG)
    report={'timestamp':datetime.now(timezone.utc).isoformat(),'workload_fixtures':[],'personality_starts':[]}
    subprocess.run(['systemctl','--user','stop','codex-buddy.service'],check=True)
    await asyncio.sleep(6.2)  # Let cached Wi-Fi expire before USB-only fixtures.
    link=None;manager=SessionManager()
    savedSchedule=None
    try:
        link=SerialLink(find_port(config)).open();request=link.request
        assert request({'op':'hello'})['firmware']=='codex-buddy-0.8.0'
        savedSchedule=request({'op':'status'})['display']['schedule_enabled']
        assert request({'op':'configure','schedule_enabled':False})['ok']
        assert request({'op':'time_sync','epoch':int(time.time())})['ok']
        request({'op':'preview','duration_ms':0})
        for load in (1,2,3,4,5,6,25,100):
            manager.update_runtime([Record(f'{i:03}','working' if i<load else 'completed') for i in range(max(40,load))])
            sample=manager.snapshot()
            assert request({'op':'snapshot','snapshot':sample})['ok'];await asyncio.sleep(2)
            status=request({'op':'status'})
            assert status['working_sessions']==load and status['working_face']==min(load,6)
            assert status['fps']>=10
            report['workload_fixtures'].append({'working':load,'face':status['working_face'],'fps':status['fps'],'free_heap':status['free_heap']})
            print('Workload passed',load,'sessions:',status['fps'],'FPS',flush=True)
        manager.update_runtime([Record(f'{i:03}','working' if 30<=i<36 else 'completed') for i in range(40)])
        sample=manager.snapshot(0);assert all(s['state']=='completed' for s in sample['sessions'])
        assert request({'op':'snapshot','snapshot':sample})['ok'];await asyncio.sleep(.2)
        assert request({'op':'status'})['working_face']==6
        report['hidden_page_workload']=True
        for phase in ('thinking','tools','replying','busy'):
            for load in (1,6):
                manager.update_runtime([Record(str(i),'working') for i in range(load)])
                sample=manager.snapshot();sample['activity']=phase
                assert request({'op':'snapshot','snapshot':sample})['ok'];await asyncio.sleep(1.2)
                status=request({'op':'status'})
                assert status['activity']==phase and status['fps']>=10
        report['phase_layers']=True
        report['other_state_fps']=[]
        for state in ('completed','idle','waiting_input'):
            manager.update_runtime([] if state=='idle' else [Record('a',state)])
            assert request({'op':'snapshot','snapshot':manager.snapshot()})['ok'];await asyncio.sleep(2)
            status=request({'op':'status'});assert status['fps']>=10
            report['other_state_fps'].append({'state':state,'fps':status['fps']})
        manager.update_runtime([Record('a','working'),Record('b','waiting_input')])
        assert request({'op':'snapshot','snapshot':manager.snapshot()})['ok'];await asyncio.sleep(.2)
        status=request({'op':'status'});assert status['state']=='waiting_input' and status['working_face']==0 and status['idle_gesture']=='none'
        report['waiting_override']=True
        origin=time.monotonic();previous='none';next_send=0
        print('Observing natural idle gestures for 50 seconds',flush=True)
        while time.monotonic()-origin<50:
            now=time.monotonic()
            if now>=next_send:
                manager.update_runtime([])
                assert request({'op':'snapshot','snapshot':manager.snapshot()})['ok'];next_send=now+2
            status=request({'op':'status'});gesture=status['idle_gesture']
            if gesture!='none' and gesture!=previous:
                elapsed=round(now-origin,3)
                report['personality_starts'].append({'elapsed_s':elapsed,'gesture':gesture,'fps':status['fps']})
                assert status['fps']>=10
                print('Idle gesture',gesture,'at',elapsed,'seconds',flush=True)
            previous=gesture
            await asyncio.sleep(.15)
        starts=report['personality_starts'];assert len(starts)>=3
        assert 4.5<=starts[0]['elapsed_s']<=15.5
        assert all(4.5<=b['elapsed_s']-a['elapsed_s']<=15.5 for a,b in zip(starts,starts[1:]))
        manager.update_runtime([Record('a','working')])
        assert request({'op':'snapshot','snapshot':manager.snapshot()})['ok'];await asyncio.sleep(.2)
        assert request({'op':'status'})['idle_gesture']=='none'
        report['gesture_cancel_on_work']=True
        manager.disconnected();assert request({'op':'snapshot','snapshot':manager.snapshot()})['ok'];await asyncio.sleep(.2)
        status=request({'op':'status'});assert status['state']=='unknown' and status['idle_gesture']=='none'
        report['offline_is_not_idle']=True
        async with Rpc(config['codex_socket']) as rpc:
            manager.update_runtime(await collect(rpc))
            manager.weekly_usage.update(await rpc.call('account/rateLimits/read',{'excludeResetCreditDetails':True}))
        assert request({'op':'snapshot','snapshot':manager.snapshot()})['ok'];await asyncio.sleep(1.2)
        report['restored_real_status']=request({'op':'status'})
        (ROOT/'docs/personality-hardware-results.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))
    finally:
        manager.close()
        if link:
            try:
                if savedSchedule is not None:link.request({'op':'configure','schedule_enabled':savedSchedule})
            except (OSError,ConnectionError,TimeoutError):pass
            finally:link.close()
        subprocess.run(['systemctl','--user','start','codex-buddy.service'],check=True)

if __name__=='__main__':asyncio.run(main())
