#!/usr/bin/env python3
"""Illustrated R4 PETG assembly manual, using actual mesh-rendered diagrams.

Requires ReportLab; run render_assembly_guide.py first. The guide does not
modify the CAD, STLs, 3MF projects or existing print package.
"""
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import ImageReader

ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/'output/pdf/assembly-guide-assets'
OUT=ROOT/'output/pdf/C3-Robot-R4-PETG-Assembly-Guide.pdf'
W,H=595.276,841.89
M=36;CW=W-2*M
TEAL='#008E89';INK='#24343D';MUTED='#566871';LIGHT='#F0F5F6';LINE='#D8E2E6'
FONT='/usr/share/fonts/truetype/dejavu/'
pdfmetrics.registerFont(TTFont('DV',FONT+'DejaVuSans.ttf'))
pdfmetrics.registerFont(TTFont('DVB',FONT+'DejaVuSans-Bold.ttf'))
pdfmetrics.registerFont(TTFont('DVM',FONT+'DejaVuSansMono.ttf'))
pdfmetrics.registerFontFamily('DV',normal='DV',bold='DVB',italic='DV',boldItalic='DVB')


class Guide:
    def __init__(self):
        OUT.parent.mkdir(parents=True,exist_ok=True)
        self.c=canvas.Canvas(str(OUT),pagesize=(W,H),pageCompression=1)
        self.c.setTitle('C3 Robot R4 PETG - Illustrated Assembly Guide')
        self.c.setAuthor('C3 Robot project')
        self.c.setSubject('Hands, arms, decorative parts, electronics and three-screw closure')
        self.views=json.loads((ASSETS/'views.json').read_text())
        self.page_number=0;self.text_boxes=[]

    def rect(self,x,y,w,h,fill=LIGHT,stroke=None,r=8):
        c=self.c;c.setFillColor(colors.HexColor(fill))
        if stroke:c.setStrokeColor(colors.HexColor(stroke))
        c.roundRect(x,H-y-h,w,h,r,fill=1,stroke=int(stroke is not None))

    def text(self,txt,x,y,w=CW,size=10,leading=None,color=INK,bold=False):
        style=ParagraphStyle('body',fontName='DVB' if bold else 'DV',fontSize=size,
                             leading=leading or size*1.42,textColor=colors.HexColor(color),spaceAfter=0)
        p=Paragraph(txt,style);_,h=p.wrap(w,900)
        if y+h>H-42:raise ValueError(f'Text overflows page {self.page_number}: {txt[:70]} ends {y+h}')
        p.drawOn(self.c,x,H-y-h)
        self.text_boxes.append({'page':self.page_number,'x':x,'top':y,'width':w,'height':h,'text':txt})
        return y+h

    def small(self,txt,x,y,w=CW):return self.text(txt,x,y,w,8,11,MUTED)

    def page(self,title,key,subtitle=None):
        c=self.c
        if self.page_number:c.showPage()
        self.page_number+=1
        c.setFillColor(colors.white);c.rect(0,0,W,H,fill=1,stroke=0)
        c.bookmarkPage(key);c.addOutlineEntry(title,key,0,False)
        self.text('C3 ROBOT  /  R4 PETG  /  ASSEMBLY',M,24,CW,8,11,TEAL,True)
        self.text(title,M,46,CW,25,30,INK,True)
        if subtitle:self.text(subtitle,M,83,CW,9.3,13,MUTED)
        c.setStrokeColor(colors.HexColor(LINE));c.setLineWidth(.7)
        c.line(M,38,W-M,38)
        c.setFont('DV',7.5);c.setFillColor(colors.HexColor(MUTED))
        c.drawString(M,24,'R4 print files | PETG | 23 November 2026')
        c.drawRightString(W-M,24,f'{self.page_number} / 8')

    def img(self,name,x,y,w,h,raw=False):
        path=Path(name) if raw else ASSETS/(name+'.png')
        iw,ih=Image.open(path).size
        scale=min(w/iw,h/ih);dw,dh=iw*scale,ih*scale
        dx=x+(w-dw)/2;dy=y+(h-dh)/2
        self.c.drawImage(ImageReader(str(path)),dx,H-dy-dh,dw,dh,mask='auto')
        return {'x':dx,'y':dy,'w':dw,'h':dh,'iw':iw,'ih':ih,'name':name}

    def project(self,box,xyz):
        v=self.views[box['name']];q=(np.array(xyz)-v['focus'])@np.array(v['basis']).T
        px=450+v['factor']*q[0]-v['crop'][0]
        py=525-v['factor']*q[1]-v['crop'][1]
        return box['x']+px/box['iw']*box['w'],box['y']+py/box['ih']*box['h']

    def arrow(self,p0,p1,color=TEAL,width=2):
        c=self.c;x0,y0=p0;x1,y1=p1
        c.setStrokeColor(colors.HexColor(color));c.setFillColor(colors.HexColor(color));c.setLineWidth(width)
        c.line(x0,H-y0,x1,H-y1)
        a=math.atan2(y1-y0,x1-x0);s=7
        pts=[(x1,y1),(x1-s*math.cos(a-.42),y1-s*math.sin(a-.42)),
             (x1-s*math.cos(a+.42),y1-s*math.sin(a+.42))]
        p=c.beginPath();p.moveTo(pts[0][0],H-pts[0][1])
        for x,y in pts[1:]:p.lineTo(x,H-y)
        p.close();c.drawPath(p,fill=1,stroke=0)

    def badge(self,number,x,y,r=9):
        c=self.c;c.setFillColor(colors.HexColor(TEAL));c.circle(x,H-y,r,fill=1,stroke=0)
        c.setFont('DVB',8);c.setFillColor(colors.white);c.drawCentredString(x,H-y-3,str(number))

    def callout(self,box,xyz,num,dx=18,dy=-12):
        p=self.project(box,xyz);q=(p[0]+dx,p[1]+dy)
        self.c.setStrokeColor(colors.HexColor(TEAL));self.c.setLineWidth(1)
        self.c.line(p[0],H-p[1],q[0],H-q[1]);self.badge(num,*q)

    def step(self,num,title,body,x,y,w):
        self.badge(num,x+10,y+11)
        yy=self.text(title,x+28,y,w-28,11,15,INK,True)
        return self.text(body,x+28,yy+5,w-28,9.5,13.6)

    def note(self,title,body,x,y,w,h):
        self.rect(x,y,w,h,fill=LIGHT,stroke=LINE)
        self.text(title,x+12,y+10,w-24,10,14,TEAL,True)
        self.text(body,x+12,y+29,w-24,9,12.8)

    def finish(self):
        assert self.page_number==8
        self.c.save()
        (ROOT/'tmp/pdfs/text-layout.json').write_text(json.dumps(self.text_boxes,indent=2)+'\n')
        print('Created',OUT)


def main():
    g=Guide()
    # 1 - overview and hardware.
    g.page('Build your robot','start','Complete illustrated guide for all 15 R4 parts. Start with the wrist diagrams on page 4 if you are fitting the hands.')
    g.img(ROOT/'output/revision-4/previews/assembled.png',30,118,286,340,raw=True)
    g.text('Orientation rule',330,128,229,13,17,TEAL,True)
    g.text('<b>Look at the screen with USB down.</b><br/>The raised arm is on your right.<br/>The lowered arm is on your left.<br/>USB is offset to your left.',330,158,229,11,17)
    g.text('Assembly route',330,252,229,13,17,TEAL,True)
    g.text('1  Identify parts and prepare joints<br/>2  Install inserts; dry-fit the scarf<br/>3  Fit hands, arms and decorations<br/>4  Install board and cable<br/>5  Fit retainer, cover and bezel',330,282,229,10,18)
    g.rect(330,392,229,39,fill='#E6F6F4')
    g.text('Hands + arms: go to page 4',342,401,205,11,16,TEAL,True)
    g.c.linkAbsolute('Hands and arms','hands',Rect=(330,H-431,559,H-392),thickness=0)
    g.text('Hardware and tools',M,478,CW,15,20,INK,True)
    g.text('<b>3 x M3 x 16 mm socket-head screws</b>, measured under the head; <b>3 x M3 heat-set inserts</b>, measured 4.65 mm outside diameter x 5.73 mm long. The planned screw stack has no added washers or spacers.',M,509,CW,10,15)
    g.text('Have an M3 socket-head driver, controlled heat-set insert tool, support-removal tools, a fine file, and a small amount of PETG-compatible adhesive for cosmetic peg joints.',M,568,CW,10,15)
    g.note('Two kinds of joint','The three rear screws secure the cover and board retainer. Hands, arms, ears, foot pads and antenna use printed pegs. They do not receive M3 screws.',M,635,CW,85)
    g.small('Diagrams are generated from the actual R4 meshes. Some views are exploded or cut away. Nominal dimensions are identification aids; full physical assembly has not been bench-verified.',M,739,CW)

    # 2 - each part identified, grouped exactly as the three color plates.
    g.page('Identify the 15 printed parts','parts','Part IDs below are used throughout this guide. Left and right always refer to the screen-facing view.')
    cols=[('WHITE / 5 PARTS',36,[('W1','front_shell','Body / front shell'),('W2','rear_cover','Rear cover + cable hatch'),('W3','board_retainer','Thick board retainer'),('W4','arm_waving','Raised arm - right'),('W5','arm_resting','Lowered arm - left')]),
          ('TEAL / 6 PARTS',214,[('T1','ear_left','Left ear'),('T2','ear_right','Right ear'),('T3','foot_pad_left','Left foot pad'),('T4','foot_pad_right','Right foot pad'),('T5','scarf','Scarf / collar'),('T6','antenna_ball','Antenna ball')]),
          ('CHARCOAL / 4 PARTS',392,[('C1','screen_bezel','Front bezel'),('C2','hand_waving','Raised hand tip'),('C3','hand_resting','Lowered hand tip'),('C4','antenna_stem','Antenna stem')])]
    for heading,x,rows in cols:
        g.text(heading,x,119,167,10,14,TEAL,True)
        for i,(code,name,label) in enumerate(rows):
            y=145+i*82
            g.rect(x,y,167,76,fill='#F5F8F9')
            g.img('part_'+name,x+5,y+4,55,63)
            g.text(f'<b>{code}</b>  {label}',x+67,y+10,95,9,12)
            g.text(name.replace('_','_<wbr/>'),x+67,y+39,95,6.5,8.5,MUTED)
    g.note('Match these pairs','W4 raised arm + C2 raised hand. W5 lowered arm + C3 lowered hand. Ears have a vertical pair of pegs; foot pads have a side-by-side pair.',M,666,CW,79)
    g.small('Colors describe the supplied white, teal and charcoal PETG projects. The small black screen is the electronic display, not another printed part.',M,760,CW)

    # 3 - preparation, insert placement, collar orientation.
    g.page('Prepare the body and collar','prepare','Heat-set the inserts while the shell is empty. Test the scarf before the arms make neck access harder.')
    box=g.img('body_rear',32,122,254,321)
    for xyz,num,dx in [((0,5.9,82.7),1,20),((21.3908,5.9,45.65),2,-20),((-21.3908,5.9,45.65),3,20)]:
        g.callout(box,xyz,num,dx,-8)
    g.small('REAR VIEW - three insert positions',43,446,238)
    g.step('1','Clean and dry-fit','Remove brims and support residue from the seat, wrist sockets, peg holes and screw recesses. Keep the fitted glass/PCB contact surfaces intact.',309,127,250)
    g.step('2','Install all three inserts','Heat-set the three M3 inserts into the 4.3 mm pilots at the marked rear-facing bosses. Keep each insert straight and flush at its entry face. Let the shell cool.',309,237,250)
    g.note('Do not glue the service parts','The board seat, retainer and rear cover must stay free of adhesive. Test the insert threads before fitting electronics.',309,358,250,89)
    scarf=g.img('scarf_fit',36,494,248,193)
    g.small('FRONT THREE-QUARTER VIEW - torso cropped',36,692,248)
    g.step('3','Dry-fit the scarf / collar','The open side faces the rear. The tail hangs toward the left rear when viewed from the screen. Offer the broad band around the neck before fitting the arms.',309,492,250)
    g.text('The C-shaped collar may need gentle flex at its open ends. Support the band, not the tail. If it will not seat with gentle pressure, stop and leave it unglued; do not force or bond it part-way.',337,618,222,9.2,13.5)
    g.small('Check the complete fit before bonding cosmetic parts. Let any adhesive cure before installing the board.',M,753,CW)

    # 4 - dedicated, opposed wrist motions and shoulder fit.
    g.page('Install the hands and arms','hands','Make each hand-to-arm subassembly outside the body, where you can support the wrist directly.')
    g.text('RIGHT / RAISED HAND',36,119,250,11,15,TEAL,True)
    g.text('LEFT / LOWERED HAND',309,119,250,11,15,TEAL,True)
    wave=g.img('hand_waving_joint',36,148,250,226)
    rest=g.img('hand_resting_joint',309,148,250,226)
    g.arrow(g.project(wave,(34,-3,44)),g.project(wave,(34,-3,39.5)))
    g.arrow(g.project(rest,(-22,-6,10)),g.project(rest,(-22,-6,15.7)))
    g.text('<b>W4 + C2: peg points DOWN.</b><br/>Align the black hand\'s peg with the hole in the raised arm\'s flat wrist. Push the hand downward into the white arm.',36,389,250,9.8,14)
    g.text('<b>W5 + C3: peg points UP.</b><br/>Put the black hand below the lowered arm. Align its upward peg with the underside wrist hole and push upward.',309,389,250,9.8,14)
    g.note('Wrist fit','Both hand pegs are nominally 3 mm; wrist sockets are 3.4 mm. Support the white wrist while seating the peg. A tiny modeled seam is intentional. Do not twist, hammer or force the hand flush.',M,475,CW,81)
    shoulder=g.img('shoulders',31,587,280,155)
    g.arrow(g.project(shoulder,(37,-1,25)),g.project(shoulder,(24,-1,25)))
    g.arrow(g.project(shoulder,(-34,-1,23)),g.project(shoulder,(-22,-1,23)))
    g.small('FRONT VIEW - arms exploded sideways; torso cropped',36,749,275)
    g.text('Seat each shoulder',329,588,230,11,15,TEAL,True)
    g.text('Align the two small shoulder pegs with the torso socket and press inward toward the body. The raised arm goes on screen-right; the lowered arm goes on screen-left.',329,613,230,9.3,13.4)
    g.text('Dry-fit first. Use only a small amount of PETG-compatible adhesive on cosmetic peg joints if needed. There are no screws in the hands or arms.',329,700,230,9,12.8)

    # 5 - distinguish similar teal pieces and antenna parts.
    g.page('Fit the feet, ears and antenna','decorations','Keep adhesive on cosmetic joints only. Leave the display opening and rear service access clear.')
    g.img('part_foot_pad_right',44,131,192,149)
    g.step('1','Foot pads: T3 + T4','The thin circular pads have two pegs side by side. Their pegged inner faces go toward the white feet; the rounded teal faces point outward. Press from the front toward the body.',267,137,292)
    g.small('REAR OF FOOT PAD - horizontal peg pair',40,287,208)
    g.img('part_ear_right',44,335,192,151)
    g.step('2','Ears: T1 + T2','The thicker oval ear domes have two pegs in a vertical pair. Match each to the two holes on a head side. Keep the flat pegged face inward and press straight toward the head center.',267,341,292)
    g.small('INNER FACE OF EAR - vertical peg pair',40,491,208)
    antenna=g.img('antenna',35,546,215,171)
    g.arrow(g.project(antenna,(3,-5,92)),g.project(antenna,(3,-5,86)))
    g.step('3','Antenna: C4 + T6','Seat the stem\'s lower peg downward into the small vertical hole on top of the head. Hold the stem near the joint while fitting the teal ball over its upper end.',267,552,292)
    g.text('Use the small top hole, not a rear-facing M3 cover boss. Support the thin stem instead of pushing hard on the ball. This antenna is decorative; route the board\'s actual antenna lead inside separately.',295,664,264,9,12.8)
    g.small('EXPLODED TOP VIEW - stem and ball separated for clarity',36,749,CW)

    # 6 - board and terminated-cable installation.
    g.page('Install the board and USB cable','electronics','USB is on screen-view LEFT. In the rear-view diagrams below, the same socket appears on the right.')
    board=g.img('board_insert',30,126,260,369)
    g.arrow(g.project(board,(-14,20,59)),g.project(board,(-14,-4,59)))
    cable=g.img('cable_route',309,126,250,369)
    g.callout(cable,(-2.825,16,5.79),1,24,-8)
    g.small('REAR VIEW - board/plug shown as simplified proxies',36,502,250)
    g.small('CUTAWAY - one side hidden to reveal the cable route',309,502,250)
    g.step('1','Insert from the rear','Connect USB-C to the board outside the enclosure. Insert the board with its screen facing forward and USB down. Seat its perimeter in the integral holder without pressing on the glass.',36,541,250)
    g.step('2','Lay in the cable','With the rear cover off, lay the cable into the open loading path and around the bend. Place the cable in the lower outlet saddle (1). Leave slack at the socket.',309,541,250)
    g.note('No connector threading','The R4 lower hatch and open-bottom cover notch let you place a terminated cable from the rear. Do not try to force either USB connector through the small round outlet.',M,682,CW,80)

    # 7 - shared clamping and front bezel.
    g.page('Close the holder and fit the bezel','close','Retainer, cover and board share the same three screws. Hold the board until the joint is secured.')
    close=g.img('retainer_cover',27,119,300,322)
    g.arrow(g.project(close,(0,62,82.7)),g.project(close,(0,50,82.7)))
    g.small('REAR THREE-QUARTER VIEW - exploded',36,449,289)
    g.step('1','Retainer W3','Put the bottom notch at USB. Its PCB-edge lands face forward toward the board; the broad flange faces the rear. Check that no rear component is trapped.',337,127,222)
    g.step('2','Cover W2','Fit the lower extension around the cable and seat the cover. Start all three M3 x 16 screws before tightening gently and evenly. Stop if the cover does not seat naturally.',337,250,222)
    g.text('The insert entry, retainer flange and cover pads form the planned 10 mm screw stack. Do not glue the retainer or cover.',365,382,194,9,12.8)
    bezel=g.img('part_screen_bezel',44,510,195,173)
    g.callout(bezel,(-18.6195,-10.2,68.75),1,-14,-4)
    g.callout(bezel,(18.6195,-10.2,68.75),2,14,-4)
    g.small('REAR OF BEZEL - two remaining locating pegs',36,696,211)
    g.step('3','Front bezel C1','Keep the rear-side USB relief at the bottom. The finished R4 bezel has two locating pegs at its upper left/right; the original bottom peg is removed by the USB cut.',267,510,292)
    g.text('Fit it from the front, with the pegs toward the shell. Press on the ring, not the screen. Keep its 36.23 mm opening centered. Confirm the powered display view before bonding the bezel.',295,628,264,9.5,13.6)
    g.note('Shared-screw reminder','Removing the rear cover also releases the board clamp. Support the board before undoing all three screws.',M,734,CW,61)

    # 8 - final check and service checklist.
    g.page('Final checks and service','checks','Finish with a powered display check and a gentle handling check before putting the robot into use.')
    checks=[('Hands and shoulders','Correct hand/arm pairs; pegs seated; no cracks; raised arm on screen-right.'),
            ('Feet, ears and collar','Rounded colored faces outward; scarf opening rearward; cosmetics seated before adhesive cures.'),
            ('Board and bezel','Board located without glass pressure; display visible through the centered aperture.'),
            ('Cable and cover','Plug fully engaged, cable in its saddle, no trapped wire, and all three screws seated gently.'),
            ('Desk stability','Both feet sit flat and the connected cable does not pull or tip the robot.')]
    y=126
    for title,body in checks:
        g.rect(M,y,12,12,fill='#FFFFFF',stroke='#7B919B',r=1)
        g.text(title,M+24,y-2,CW-24,10.5,14,INK,True)
        y=g.text(body,M+24,y+19,CW-24,9.4,13.3)+20
    g.text('If something does not fit',M,469,CW,14,19,INK,True)
    rows=[('Hand will not seat','Check that the 3 mm printed peg is intact and the wrist bore is clear. Match C2/W4 or C3/W5. Do not use a screw or force the peg.'),
          ('Cosmetic joint is loose','Dry-fit and align it first, then use a small amount of PETG-compatible adhesive. Let it cure before moving the part.'),
          ('Cover will not close','Recheck cable routing, retainer orientation, screw alignment and hardware length. Do not use screws to force the cover into place.'),
          ('Scarf resists seating','Leave it unglued. Check support residue and orientation; do not force the C-shaped band or pull on its tail.')]
    y=502
    for i,(title,body) in enumerate(rows):
        if i%2==0:g.rect(M,y-3,CW,47,fill='#F5F8F9',r=3)
        g.text(title,M+8,y,146,9.2,12.8,TEAL,True)
        g.text(body,M+164,y,CW-172,8.5,11.7)
        y+=52
    g.note('Opening it later','Support the board, unplug power, then remove the three shared cover screws. Lift away the cover around the cable. Keep the retainer and board supported as you service the electronics.',M,720,CW,76)
    g.finish()


if __name__=='__main__':main()
