#!/usr/bin/env python3
"""Explicit USB maintenance: typed attention, priority, freshness and real recovery."""
import asyncio
from datetime import datetime,timezone
import json
import subprocess
import time
from bridge.device import SerialLink,find_port
from bridge.main import load_config,DEFAULT_CONFIG,ROOT
from bridge.session_manager import SessionManager,Record
from bridge.codex_monitor import Rpc,collect

async def main():
    config=load_config(DEFAULT_CONFIG);manager=SessionManager();link=None
    report={'timestamp':datetime.now(timezone.utc).isoformat(),'cases':[]}
    records=[Record(f'{i:03}','completed') for i in range(40)]+[Record('child','working',parent='039')]
    subprocess.run(['systemctl','--user','stop','codex-buddy.service'],check=True)
    await asyncio.sleep(6.2)  # Let cached Wi-Fi expire before USB-only fixtures.
    savedSchedule=None
    try:
        link=SerialLink(find_port(config)).open();request=link.request
        assert request({'op':'hello'})['firmware']=='codex-buddy-0.8.0'
        savedSchedule=request({'op':'status'})['display']['schedule_enabled']
        assert request({'op':'configure','schedule_enabled':False})['ok']
        assert request({'op':'time_sync','epoch':int(time.time())})['ok']
        async def display(snapshot,want,state='waiting_input'):
            assert request({'op':'snapshot','snapshot':snapshot})['ok']
            await asyncio.sleep(2)
            samples=[]
            for _ in range(3):
                value=request({'op':'status'})
                assert value['state']==state and value['attention']==want and value['fps']>=10
                samples.append(value['fps']);await asyncio.sleep(.35)
            report['cases'].append({'attention':want,'state':state,'fps':samples,'free_heap':value['free_heap']})
            print('Attention passed:',want,state,samples,flush=True)
        manager.update_runtime(records)
        manager.observe('r',{'method':'request','thread':'000','turn':'t','request':'ap','request_kind':'approval'})
        manager.observe('r',{'method':'request','thread':'child','turn':'t','request':'q','request_kind':'question'})
        snapshot=manager.snapshot(0)
        assert snapshot['sessions'][0]['attention']=='approval' and snapshot['attention']=='question'
        await display(snapshot,'question');report['hidden_question_priority']=True
        manager.observe('r',{'method':'resolved','thread':'child','request':'q'})
        manager.update_runtime(records)
        await display(manager.snapshot(0),'approval');report['partial_resolution_reveals_approval']=True
        manager.observe('r',{'method':'resolved','thread':'000','request':'ap'})
        manager.update_runtime([Record('done','completed')]);await display(manager.snapshot(),'none','completed')
        manager.update_runtime([Record('legacy','waiting_input')]);sample=manager.snapshot();sample.pop('attention')
        await display(sample,'unknown');report['legacy_snapshot']=True
        sample=manager.snapshot();sample['attention']='not-a-kind';await display(sample,'unknown')
        sample['attention']='approval';sample['verified_age_ms']=9500
        assert request({'op':'snapshot','snapshot':sample})['ok'];await asyncio.sleep(.8)
        value=request({'op':'status'});assert value['state']=='unknown' and value['attention']=='none'
        report['stale_attention_cleared']=True
        manager.disconnected();await display(manager.snapshot(),'none','unknown')
        async with Rpc(config['codex_socket']) as rpc:
            manager.update_runtime(await collect(rpc))
            manager.weekly_usage.update(await rpc.call('account/rateLimits/read',{'excludeResetCreditDetails':True}))
        live=manager.snapshot();assert live['monitor_connected']
        assert request({'op':'snapshot','snapshot':live})['ok'];await asyncio.sleep(1)
        value=request({'op':'status'});assert value['state']==live['state'] and value['attention']==live['attention']
        report['real_codex_restored']=value
        (ROOT/'docs/attention-hardware-results.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2),flush=True)
    finally:
        manager.close()
        if link:
            try:
                if savedSchedule is not None:link.request({'op':'configure','schedule_enabled':savedSchedule})
            except (OSError,ConnectionError,TimeoutError):pass
            finally:link.close()
        subprocess.run(['systemctl','--user','start','codex-buddy.service'],check=True)

if __name__=='__main__':asyncio.run(main())
