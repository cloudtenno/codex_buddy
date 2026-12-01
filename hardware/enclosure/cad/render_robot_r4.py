#!/usr/bin/env python3
"""Actual-geometry renders for the complete R4 PETG release."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from render_robot import render

ROOT=Path(__file__).resolve().parents[1]

def sheet(output):
    canvas=Image.new('RGB',(2400,1500),'#F7F9FA');d=ImageDraw.Draw(canvas)
    font='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    bold='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    title=ImageFont.truetype(bold,42);sub=ImageFont.truetype(font,24);small=ImageFont.truetype(font,21)
    d.text((68,38),'C3 ROBOT  /  R4 PETG',font=title,fill='#26343D')
    d.text((68,100),'100 mm tall  ·  USB-C on screen-view left  ·  Three PETG color plates',font=sub,fill='#52646E')
    placements=[('assembled',(30,170,930,1250)),('front',(930,160,1640,840)),('rear',(1640,160,2360,840)),('exploded',(1000,840,2320,1460))]
    for name,box in placements:
        im=Image.open(output/'previews'/f'{name}.png').convert('RGB')
        if name=='exploded':
            im=im.crop((0,50,900,1000))
        im.thumbnail((box[2]-box[0],box[3]-box[1]))
        canvas.paste(im,(box[0]+(box[2]-box[0]-im.width)//2,box[1]))
    d.text((85,1260),'White shell · Teal accents · Charcoal bezel',font=sub,fill='#26343D')
    d.text((85,1303),'Rendered from the exported 3D geometry.',font=small,fill='#52646E')
    d.text((85,1338),'Face graphics are screen content, not printed parts.',font=small,fill='#52646E')
    d.text((85,1385),'Full robot: 15 parts in white, teal and charcoal PETG.',font=small,fill='#008C87')
    canvas.save(output/'previews'/'design-sheet.png')


if __name__=='__main__':
    output=ROOT/'output/revision-4'
    render(output,'assembled','quarter')
    render(output,'front','front')
    render(output,'rear','rear')
    render(output,'service','rear',open_back=True)
    render(output,'exploded','quarter',exploded=True)
    sheet(output)
    print('Rendered complete R4 PETG robot')
