#!/usr/bin/env python3
"""Explicit maintenance: stop the serial owner, test the MCU, always restart it."""
import asyncio
import copy
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import time
from bridge.device import SerialLink,find_port
from bridge.main import load_config,DEFAULT_CONFIG,ROOT
from bridge.codex_monitor import Rpc,collect
from bridge.session_manager import SessionManager,Record


async def main():
    config=load_config(DEFAULT_CONFIG);port=find_port(config)
    report={'timestamp':datetime.now(timezone.utc).isoformat(),'transport':'usb','synthetic_counts':[],'malformed_rejected':[]}
    subprocess.run(['systemctl','--user','stop','codex-buddy.service'],check=True)
    await asyncio.sleep(6.2)  # Let cached Wi-Fi expire before USB-only fixtures.
    link=None;savedSchedule=None
    try:
        link=SerialLink(port).open();request=link.request
        hello=request({'op':'hello'});assert hello['protocol']==2
        savedSchedule=request({'op':'status'}).get('display',{}).get('schedule_enabled')
        if savedSchedule is not None:assert request({'op':'configure','schedule_enabled':False})['ok']
        assert request({'op':'time_sync','epoch':int(time.time())})['ok']
        request({'op':'preview','duration_ms':0})
        report['before']=request({'op':'status'})
        assert report['before']['clock_synced']
        assert abs(report['before']['epoch']-time.time())<3
        for count in (0,1,24,25,50,100):
            manager=SessionManager();manager.update_runtime([Record(f'{i:03}','working' if i%3==0 else 'completed') for i in range(count)])
            pages=manager.snapshot()['page_count']
            for page in range(pages):
                snapshot=manager.snapshot(page)
                assert request({'op':'snapshot','snapshot':snapshot})['ok']
                actual=request({'op':'status'})
                assert actual['total_sessions']==count and actual['page']==page
                assert actual['state']==snapshot['state']
            report['synthetic_counts'].append({'count':count,'pages':pages,'ok':True});manager.close()
        manager=SessionManager();manager.update_runtime([Record('a','completed')]);valid=manager.snapshot()
        report['weekly_ring_fixtures']=[]
        for remaining in (100,74,25,10,0,None):
            sample=copy.deepcopy(valid)
            sample['weekly_usage']={'available':False} if remaining is None else {
                'available':True,'remaining_percent':remaining,'valid_for_ms':300000}
            assert request({'op':'snapshot','snapshot':sample})['ok']
            actual=request({'op':'status'})
            assert actual['weekly_usage']['available']==(remaining is not None)
            if remaining is not None:assert actual['weekly_usage']['remaining_percent']==remaining
            report['weekly_ring_fixtures'].append({'remaining':remaining,'ok':True})
        sample=copy.deepcopy(valid);sample['weekly_usage']={'available':True,'remaining_percent':74,'valid_for_ms':1000}
        assert request({'op':'snapshot','snapshot':sample})['ok'];await asyncio.sleep(1.2)
        assert not request({'op':'status'})['weekly_usage']['available']
        report['device_quota_expiry']=True
        manager.update_runtime([Record('a','working')]);report['activity_fixtures']=[]
        for phase in ('busy','thinking','tools','replying'):
            sample=manager.snapshot();sample['activity']=phase
            assert request({'op':'snapshot','snapshot':sample})['ok'];await asyncio.sleep(2)
            actual=request({'op':'status'})
            assert actual['activity']==phase and actual['fps']>=10
            report['activity_fixtures'].append({'activity':phase,'fps':actual['fps'],'free_heap':actual['free_heap']})
        manager.update_runtime([Record('a','completed')]);valid=manager.snapshot()
        for name,(key,value) in {'version':('version',2),'counts':('counts',{}),'age':('verified_age_ms','bad'),'state':('state','invalid')}.items():
            bad=copy.deepcopy(valid);bad[key]=value
            assert request({'op':'snapshot','snapshot':bad})['ok'] is False
            report['malformed_rejected'].append(name)
        for value in (-1,'not-time',5000000000):
            assert not request({'op':'time_sync','epoch':value})['ok']
        assert request({'op':'snapshot','snapshot':valid})['ok']
        before=request({'op':'status'});await asyncio.sleep(11)
        stale=request({'op':'status'})
        assert not stale['monitor_connected'] and stale['state']=='unknown'
        assert stale['epoch']-before['epoch']>=10
        report['stale_and_clock_holdover']=stale
        manager.close()
        manager=SessionManager()
        async with Rpc(config['codex_socket']) as rpc:
            manager.update_runtime(await collect(rpc))
            manager.weekly_usage.update(await rpc.call('account/rateLimits/read',{'excludeResetCreditDetails':True}))
        live=manager.snapshot();assert live['monitor_connected']
        assert request({'op':'snapshot','snapshot':live})['ok']
        assert request({'op':'migrate_usb'})['ok']
        await asyncio.sleep(2)
        actual=request({'op':'status'})
        assert actual['monitor_connected'] and actual['state']==live['state']
        assert actual['total_sessions']==live['total_sessions'] and not actual['legacy_wifi_keys_present']
        assert actual['weekly_usage']['available']==live['weekly_usage']['available']
        if live['weekly_usage']['available']:
            assert actual['weekly_usage']['remaining_percent']==live['weekly_usage']['remaining_percent']
        report['real_weekly_usage_via_usb']=live['weekly_usage']
        report['real_codex_via_usb']={'state':live['state'],'sessions':live['total_sessions'],'device':actual}
        # Reopen without resetting the chip; uptime must continue monotonically.
        link.close();link=SerialLink(port).open();request=link.request
        assert request({'op':'hello'})['ok']
        reopened=request({'op':'status'});assert reopened['uptime_ms']>=actual['uptime_ms']
        report['reopen_without_reset']=True
        manager.close()
        (ROOT/'docs/hardware-results.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))
    finally:
        if link:
            try:
                if savedSchedule is not None:link.request({'op':'configure','schedule_enabled':savedSchedule})
            except (OSError,ConnectionError,TimeoutError):pass
            finally:link.close()
        subprocess.run(['systemctl','--user','start','codex-buddy.service'],check=True)

if __name__=='__main__':asyncio.run(main())
