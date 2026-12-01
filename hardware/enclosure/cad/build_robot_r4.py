#!/usr/bin/env python3
"""R4 full robot: preserved R3 structure, screen-left USB, PETG plate poses.

Geometry is inherited from the frozen R3 generator. The socket and service
hatch are parameter-driven; only their X datums change in this revision.
"""
import argparse
import json
from pathlib import Path

from build_robot_r3 import Model as R3Model, ROOT
from export_robot_r4 import export


class Model(R3Model):
    def build(self):
        super().build()
        # A terminated plug cannot pass the small closed rear cable exit.
        # Transfer a lower loading hatch to the existing cover. Its lower
        # edge splits the cable outlet, so the cover cannot trap the cable.
        g,p=self.g,self.p
        cx=self.socket_x
        loading_top=self.port_z-p['usb_plug_length']+.5
        opening=g.box((cx,9.6,(self.cable_exit_z+loading_top)/2),
                      (12.4,37.2,loading_top-self.cable_exit_z))
        patch_box=g.box((cx,15,(self.cable_exit_z+.2+17.1)/2),
                        (12.,26.,17.1-self.cable_exit_z-.2))
        skin=g.cut(g.ellipsoid(p['body_center'],p['body_radii']),
                   g.ellipsoid(p['body_center'],[r-2.8 for r in p['body_radii']]),
                   self.plug_clearance,self.cable_path)
        patch=g.intersect(skin,patch_box)
        self.parts['rear_cover']=(g.union(self.parts['rear_cover'][0],patch),'white')
        self.parts['front_shell']=(g.cut(self.parts['front_shell'][0],opening),'white')
        self.cable_loading_patch=patch
        # These are the final plate poses, also used by standalone R4 STLs.
        self.print_rotations.update({
            'front_shell':(-90,0,0),'board_retainer':(-90,0,0),
            'foot_pad_left':(90,0,0),'foot_pad_right':(90,0,0),
            'hand_waving':(180,0,0),'hand_resting':(0,0,0),
            'scarf':(90,0,0)})
        self.notes['front_shell']='Rear side toward bed; fitted front lip upward. Tree support beneath curved body and rear collar; keep insert bores and contact faces clear.'
        for n in ('foot_pad_left','foot_pad_right'):
            self.notes[n]='Rounded outer face toward bed, pegs upward; localized support beneath the curved face.'
        for n in ('hand_waving','hand_resting'):
            self.notes[n]='Rounded tip toward bed, locating peg upward; localized support beneath the curved face.'
        self.notes['scarf']='Print on its side with localized support; attach after electronics and cable are fitted.'
        self.notes['rear_cover']+=' Integral 2.8 mm lower cable hatch with an open-bottom cable notch.'
        return self


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parameters',type=Path,default=Path(__file__).with_name('parameters_r4.json'))
    parser.add_argument('--output',type=Path,default=ROOT/'output/revision-4')
    parser.add_argument('--backend',choices=['manifold','cadquery'],default='manifold')
    args=parser.parse_args()
    p=json.loads(args.parameters.read_text())
    export(Model(p,args.backend).build(),args.output)


if __name__=='__main__':main()
