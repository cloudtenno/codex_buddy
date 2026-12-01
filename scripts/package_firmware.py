#!/usr/bin/env python3
"""Package the exact built images and C3 flash offsets; secrets are never merged."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tomllib

ROOT=Path(__file__).resolve().parent.parent


def main():
    out=ROOT/'release';out.mkdir(exist_ok=True)
    build=ROOT/'firmware/.pio/build/buddy'
    images=[(0x0,build/'bootloader.bin'),(0x8000,build/'partitions.bin'),
            (0xe000,Path.home()/'.platformio/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin'),
            (0x10000,build/'firmware.bin')]
    args=[str(ROOT/'.venv/bin/esptool'),'--chip','esp32c3','merge-bin','-o',str(out/'codex-buddy-merged.bin'),
          '--flash-mode','dio','--flash-freq','80m','--flash-size','4MB']
    entries=[]
    for offset,path in images:
        target=out/path.name;shutil.copy2(path,target)
        args.extend([hex(offset),str(target)])
        entries.append({"file":target.name,"offset":hex(offset),"sha256":hashlib.sha256(target.read_bytes()).hexdigest()})
    subprocess.run(args,check=True)
    merged=out/'codex-buddy-merged.bin'
    entries.append({"file":merged.name,"offset":"0x0","sha256":hashlib.sha256(merged.read_bytes()).hexdigest()})
    version=tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version']
    (out/'manifest.json').write_text(json.dumps({"version":version,"chip":"esp32c3","flash_size":"4MB","partition_layout":"dual-ota-4mb-v1","ota":{"file":"firmware.bin","max_image_bytes":0x1f0000},"images":entries},indent=2)+'\n')
    (out/'SHA256SUMS').write_text(''.join(f"{x['sha256']}  {x['file']}\n" for x in entries))
    print('Firmware package:',out)

if __name__=='__main__':main()
