#!/usr/bin/env python3
"""Native SVG datum diagram; optionally rasterized by installed CairoSVG."""
import json
import shutil
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def main():
    p=json.loads((ROOT/'cad/parameters_r4.json').read_text())
    assert p['usb_socket_offset_x']==-2.825
    scale=11.;y=310.
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="680" viewBox="0 0 1200 680">',
         '<rect width="1200" height="680" fill="#f7f9fa"/>',
         '<style>text{font-family:DejaVu Sans,Arial,sans-serif;fill:#26343d} .title{font-size:27px;font-weight:bold} .body{font-size:19px} .small{font-size:16px}</style>',
         '<text x="35" y="40" class="title">R4 USB POSITION / SAME BOARD, TWO VIEWS</text>']
    for cx,sign,title in ((300,1,'SCREEN FACING YOU: socket LEFT'),
                          (900,-1,'LOOKING AT REAR: socket RIGHT')):
        sx=cx+sign*p['usb_socket_offset_x']*scale
        flare=p['usb_flare_width']*scale;socket=p['usb_socket_width']*scale
        bottom=y+(p['board_upright_height']-p['circular_assembly_diameter']/2)*scale
        svg.extend([
            f'<text x="{cx-260}" y="86" class="body">{title}</text>',
            f'<circle cx="{cx}" cy="{y}" r="{p["circular_assembly_diameter"]/2*scale}" fill="#ead8a2" stroke="#907c48" stroke-width="2"/>',
            f'<rect x="{cx-flare/2}" y="{bottom-70}" width="{flare}" height="70" fill="#ead8a2" stroke="#907c48" stroke-width="2"/>',
            f'<circle cx="{cx}" cy="{y}" r="{p["display_face_diameter"]/2*scale}" fill="{("#19272d" if sign==1 else "#c9b16f")}"/>',
            f'<path d="M {cx} 102 V {bottom+5}" stroke="#85969e" stroke-width="1.5" stroke-dasharray="6 6"/>',
            f'<rect x="{sx-socket/2}" y="{bottom-30}" width="{socket}" height="30" rx="14" fill="#505d64" stroke="#23343b" stroke-width="2"/>',
            f'<rect x="{sx-socket/2+9}" y="{bottom-21}" width="{socket-18}" height="12" rx="5" fill="#172025"/>',
            f'<text x="{cx-225}" y="{bottom+28}" class="small">9.00 mm socket; 14.65 mm centered flare</text>',
            f'<text x="{cx-195}" y="585" class="body">Socket center: {("−" if sign==1 else "+")}2.825 mm in this view</text>',
            f'<text x="{cx-170}" y="615" class="small">USB points DOWN. Centerline is dashed.</text>'])
    svg.append('<text x="35" y="660" class="small">Schematic projection. Front and rear views show the same board, with USB pointing down.</text></svg>')
    folder=ROOT/'output/revision-4/previews';folder.mkdir(parents=True,exist_ok=True)
    data='\n'.join(svg)
    (folder/'usb-orientation.svg').write_text(data+'\n')
    try:
        import cairosvg
    except ImportError:
        if shutil.which('convert'):
            subprocess.run(['convert','-background','#f7f9fa',str(folder/'usb-orientation.svg'),str(folder/'usb-orientation.png')],check=True)
    else:
        cairosvg.svg2png(bytestring=data.encode(),write_to=str(folder/'usb-orientation.png'))
    print('Wrote R4 USB orientation diagram')


if __name__=='__main__':main()
