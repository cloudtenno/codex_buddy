#!/usr/bin/env python3
"""Capture the shared C++ renderer, then encode GIFs; never a parallel UI."""
import argparse
from pathlib import Path
import subprocess
import tempfile
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parent.parent
SCENARIOS=("wifi","usb","wifi_offline","completed","working","waiting_input","idle","offline","mixed","multiple_input","pagination","celebration","transitions",
           "thinking","tools","replying","busy","quota_100","quota_74","quota_25","quota_10","quota_0","quota_unknown",
           "work_1","work_2","work_3","work_4","work_5","work_6","work_12","work_hidden",
           "idle_yawn","idle_wink","idle_look","idle_doze","idle_grin","idle_puff","idle_life","question","approval","mixed_attention","attention_unknown")


def main():
    parser=argparse.ArgumentParser();parser.add_argument("scenarios",nargs="*",default=SCENARIOS)
    args=parser.parse_args();out=ROOT/"assets/previews";out.mkdir(parents=True,exist_ok=True)
    sheet=Image.new("RGB",(240*5,270*((len(args.scenarios)+4)//5)),(24,28,33));draw=ImageDraw.Draw(sheet)
    for i,name in enumerate(args.scenarios):
        with tempfile.TemporaryDirectory(prefix="buddy-frames-") as tmp:
            subprocess.run([str(ROOT/"build/simulator/buddy-preview"),name,tmp,"60" if name=="idle_life" else "12"],check=True)
            frames=[Image.open(p).convert("RGB") for p in sorted(Path(tmp).glob("*.ppm"))]
            poster=frames[14] if name.startswith("idle_") and name!="idle_life" else frames[0]
            poster.save(out/(name+".png"))
            # GIF timing is in 10 ms units: 80/80/90 ms gives exactly 12 FPS.
            durations=([80,80,90]*((len(frames)+2)//3))[:len(frames)]
            frames[0].save(out/(name+".gif"),save_all=True,append_images=frames[1:],duration=durations,loop=0,optimize=True)
            sheet.paste(poster,((i%5)*240,(i//5)*270))
            draw.text(((i%5)*240+8,(i//5)*270+246),name,fill=(220,230,235))
            print("Exported",name,flush=True)
    sheet.save(out/"contact-sheet.png")
    for filename,names in (("attention-faces",["question","approval","mixed_attention","attention_unknown"]),
                           ("workload-faces",[f"work_{n}" for n in range(1,7)]),
                           ("idle-gestures",["idle_yawn","idle_wink","idle_look","idle_doze","idle_grin","idle_puff"])):
        if not set(names)<=set(args.scenarios):continue
        strip=Image.new("RGB",(240*len(names),270),(24,28,33));labels=ImageDraw.Draw(strip)
        for i,name in enumerate(names):
            with Image.open(out/(name+".png")) as poster:strip.paste(poster,(i*240,0))
            labels.text((i*240+8,246),name,fill=(220,230,235))
        strip.save(out/(filename+".png"))

if __name__=="__main__":main()
