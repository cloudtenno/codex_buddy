#!/usr/bin/env python3
"""One-time USB migration to two OTA slots, preserving NVS and a private backup."""
import os
from pathlib import Path
import subprocess
from bridge.device import find_port
from bridge.main import load_config,DEFAULT_CONFIG,ROOT


def main():
    c=load_config(DEFAULT_CONFIG);port=find_port(c);build=ROOT/'firmware/.pio/build/buddy'
    for name in ('bootloader.bin','partitions.bin','firmware.bin'):
        if not (build/name).exists():raise SystemExit('Build firmware first')
    backup=ROOT/'.local/backups/pre-ota-0.6.0.bin'
    tool=[str(ROOT/'.venv/bin/esptool'),'--chip','esp32c3','--port',port,'--baud','460800']
    subprocess.run(['systemctl','--user','stop','codex-buddy-soak.service'],capture_output=True)
    subprocess.run(['systemctl','--user','stop','codex-buddy.service'],check=True)
    try:
        if backup.exists():raise SystemExit('Migration backup exists; use documented USB recovery instead of repeating migration')
        backup.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        # Set permissions before esptool writes credential-bearing flash data.
        backup.touch(mode=0o600)
        subprocess.run(tool+['read-flash','0','0x400000',str(backup)],check=True)
        if backup.stat().st_size!=0x400000:raise RuntimeError('Incomplete backup; refusing migration')
        bootapp=Path.home()/'.platformio/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin'
        subprocess.run(tool+['write-flash','--flash-mode','dio','--flash-freq','80m','--flash-size','4MB',
                       '0x0',str(build/'bootloader.bin'),'0x8000',str(build/'partitions.bin'),
                       '0xe000',str(bootapp),'0x10000',str(build/'firmware.bin')],check=True)
    finally:subprocess.run(['systemctl','--user','start','codex-buddy.service'],check=True)

if __name__=='__main__':main()
