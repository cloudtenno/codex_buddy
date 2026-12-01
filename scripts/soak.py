#!/usr/bin/env python3
"""Sample the serial owner's cached health; never open the USB port here."""
import argparse
import asyncio
import json
import time
from pathlib import Path
from bridge.main import load_config,DEFAULT_CONFIG,device_api

async def main():
    parser=argparse.ArgumentParser();parser.add_argument('--seconds',type=int,default=86400)
    parser.add_argument('--interval',type=int,default=60)
    parser.add_argument('--out',type=Path,default=Path('.local/usb-soak.jsonl'))
    args=parser.parse_args();args.out.parent.mkdir(parents=True,exist_ok=True)
    config=load_config(DEFAULT_CONFIG);deadline=time.monotonic()+args.seconds
    with args.out.open('a',buffering=1) as log:
        while time.monotonic()<deadline:
            try:sample=await device_api(config)
            except Exception as exc:sample={'error':type(exc).__name__}
            sample['sample_unix']=time.time();log.write(json.dumps(sample)+'\n')
            await asyncio.sleep(min(args.interval,max(0,deadline-time.monotonic())))

if __name__=='__main__':asyncio.run(main())
