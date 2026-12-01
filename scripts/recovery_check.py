#!/usr/bin/env python3
"""Verify service restart and actual MCU reset with recovery to real USB data."""
import asyncio
from datetime import datetime,timezone
import json
import subprocess
import time
from bridge.main import ROOT,load_config,DEFAULT_CONFIG,device_api
from bridge.device import SerialLink,find_port

async def ready(config,deadline=30,quota=False):
    stop=time.monotonic()+deadline
    while time.monotonic()<stop:
        try:
            value=await device_api(config)
            if (value['connected'] and not value['status_stale'] and value['status'].get('clock_synced')
                    and value['status'].get('monitor_connected') and value['status'].get('fps',0)>=10
                    and (not quota or value['status'].get('weekly_usage',{}).get('available'))):return value
        except Exception:pass
        await asyncio.sleep(.2)
    raise TimeoutError('USB service failed to recover')

async def main():
    c=load_config(DEFAULT_CONFIG);before=await ready(c)
    quota=before['status'].get('weekly_usage',{}).get('available',False)
    port=find_port(c)
    try:SerialLink(port).open()
    except Exception:exclusive=True
    else:raise AssertionError('Service did not own port exclusively')
    subprocess.run(['systemctl','--user','restart','codex-buddy.service'],check=True)
    restarted=await ready(c,quota=quota)
    assert restarted['status']['uptime_ms']>=before['status']['uptime_ms']
    subprocess.run(['systemctl','--user','stop','codex-buddy.service'],check=True)
    try:
        log=ROOT/'.local/usb-reset-check.log'
        with log.open('w') as f:
            subprocess.run([str(ROOT/'.venv/bin/esptool'),'--chip','esp32c3','--port',port,'run'],check=True,stdout=f,stderr=subprocess.STDOUT,timeout=20)
    finally:subprocess.run(['systemctl','--user','start','codex-buddy.service'],check=True)
    reset=await ready(c,quota=quota)
    assert reset['status']['uptime_ms']<restarted['status']['uptime_ms']
    assert abs(reset['status']['epoch']-time.time())<3
    assert reset['status']['legacy_wifi_keys_present'] is False
    report={'timestamp':datetime.now(timezone.utc).isoformat(),'exclusive_serial_owner':exclusive,
            'service_restart_without_mcu_reset':True,'mcu_reset_clock_and_status_recovery':True,
            'weekly_allowance_recovery':quota,
            'after_service_restart':restarted,'after_mcu_reset':reset,
            'physical_cable_unplug':'not performed; disappearance and renumbering covered by automated transport tests'}
    (ROOT/'docs/usb-recovery-results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':asyncio.run(main())
