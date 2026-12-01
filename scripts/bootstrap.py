#!/usr/bin/env python3
"""Install project dependencies and the pinned upstream simulator library."""
from pathlib import Path
import io
import subprocess
import sys
import tarfile
import urllib.request

ROOT=Path(__file__).resolve().parent.parent


def main():
    subprocess.run(["uv","venv",str(ROOT/".venv"),"--python","python3"],check=True)
    subprocess.run(["uv","pip","install","--python",str(ROOT/".venv/bin/python"),"-r",str(ROOT/"requirements.lock")],check=True)
    subprocess.run(["uv","pip","install","--python",str(ROOT/".venv/bin/python"),"-e",str(ROOT)],check=True)
    vendor=ROOT/"vendor";vendor.mkdir(exist_ok=True)
    if not (vendor/"LovyanGFX").exists():
        url="https://codeload.github.com/lovyan03/LovyanGFX/tar.gz/refs/tags/1.3.0"
        data=urllib.request.urlopen(url,timeout=60).read()
        with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as archive:
            archive.extractall(vendor,filter="data")
        (vendor/"LovyanGFX-1.3.0").rename(vendor/"LovyanGFX")
    subprocess.run(["cmake","-S",str(ROOT/"simulator"),"-B",str(ROOT/"build/simulator"),"-DCMAKE_BUILD_TYPE=Release"],check=True)
    subprocess.run(["cmake","--build",str(ROOT/"build/simulator"),"-j","8"],check=True)

if __name__=="__main__":main()
