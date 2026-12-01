#!/usr/bin/env python3
"""Revision 2 measured-fit robot enclosure. Coordinates: X right, Y rear, Z up; all mm.

Run: python3 cad/build_robot_r2.py --backend manifold
Or:  python3 cad/build_robot_r2.py --backend cadquery --output output/analytic
The same constructive geometry is used by both backends. Only the offline
Manifold backend has been exercised in the delivered prototype.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from geometry import Geometry, radial

ROOT = Path(__file__).resolve().parents[1]


class Model:
    def __init__(self, parameters, backend="manifold"):
        self.p = parameters
        self.g = Geometry(backend, parameters["mesh_segments"])
        self.parts = {}
        self.references = {}
        self.print_rotations = {}
        self.notes = {}
        self.z = parameters["head_center_z"]

    def add(self, name, shape, color, rotation=(0,0,0), note=""):
        self.parts[name] = (shape, color)
        self.print_rotations[name] = rotation
        self.notes[name] = note
        print(f"  {name}: {self.g.volume(shape):.1f} mm³", flush=True)
        return shape

    def ycyl(self, x, z, y1, y2, radius):
        return self.g.cylinder((x,y1,z), (x,y2,z), radius)

    def ring(self, outer, inner, y1, y2, z=None):
        z = self.z if z is None else z
        return self.g.cut(self.ycyl(0,z,y1,y2,outer), self.ycyl(0,z,y1-1,y2+1,inner))

    def pill_head(self, radius, depth):
        p,g,z = self.p,self.g,self.z
        f,b = p['head_core_front_y'],p['head_core_back_y']
        front = g.clip(g.ellipsoid((0,f,z),(radius,depth,radius)),1,upper=f)
        back = g.clip(g.ellipsoid((0,b,z),(radius,depth,radius)),1,lower=b)
        return g.union(front,self.ycyl(0,z,f,b,radius),back)

    def usb_path(self):
        """Plug clearance plus quarter-circle cable path into the rear base exit."""
        p,g,z = self.p,self.g,self.z
        # The connector tab adds the difference between the upright envelope
        # and the circular diameter to the bottom, not to the top.
        port_z = z + p['circular_assembly_diameter']/2 - p['board_upright_height']
        # Screen-view left edge of socket aligns with left edge of centered flare.
        self.socket_x = -(p['usb_flare_width']-p['usb_socket_width'])/2
        self.socket_y = p['display_front_y'] + (p['measured_stack_depth']+p['usb_socket_rear_depth'])/2
        cy = self.socket_y
        cx = self.socket_x
        plug_bottom = port_z - p['usb_plug_length']
        c = 2*p['usb_clearance_per_side']
        plug = g.box((cx,cy,(port_z+plug_bottom)/2),
                     (p['usb_plug_width']+c,p['usb_plug_depth']+c,p['usb_plug_length']+1))
        r = p['usb_bend_radius']
        cr = p['usb_cable_diameter']/2 + .8
        path = []
        previous = (cx,cy,plug_bottom)
        for t in np.linspace(0,math.pi/2,13)[1:]:
            current = (cx, cy+r*(1-math.cos(t)), plug_bottom-r*math.sin(t))
            path.append(g.capsule(previous,current,cr))
            previous = current
        path.append(g.capsule(previous,(cx,26,previous[2]),cr))
        self.cable_path = g.union(*path)
        self.plug_clearance = plug
        self.port_z = port_z
        self.cable_exit_z = previous[2]
        return g.union(plug,self.cable_path)

    def build(self):
        p,g,z = self.p,self.g,self.z
        radius = p['head_diameter']/2
        wall = p['shell_wall']
        split = p['rear_split_y']
        outer = g.clip(self.pill_head(radius,p['head_cap_depth']),1,lower=p['front_plane_y'])
        inner = self.pill_head(radius-wall,p['head_cap_depth']-wall)
        head = g.cut(outer,inner)
        shell = g.clip(head,1,upper=split)
        cover = g.clip(head,1,lower=split+p['assembly_gap'])

        # Hollow seated torso; solid foot lobes give a broad flat footprint.
        body = g.ellipsoid(p['body_center'],p['body_radii'])
        body_inner = g.ellipsoid(p['body_center'],[r-wall for r in p['body_radii']])
        body = g.cut(body,body_inner)
        feet = [g.ellipsoid((x,-10,8),(10,10,10)) for x in (-11,11)]
        # Neck bridge encloses the downward USB plug behind the scarf.
        bridge = g.ellipsoid((0,-3,29),(16,15,15))
        body = g.union(body,*feet,bridge)
        body = g.clip(body,2,lower=0)
        shell = g.union(shell,body)
        usb = self.usb_path()
        shell = g.cut(shell,usb)

        # Board access bore leaves the active face completely unobscured.
        cavity_r = max(p['circular_assembly_diameter'],p['board_upright_width'])/2+p['board_radial_clearance']
        shell = g.cut(shell,self.ycyl(0,z,-24,-4,cavity_r+.05))

        # Three shared rearward M3 posts. Only these receive heat-set inserts.
        mount_r = p['shared_mount_radius']
        mounts = [radial(a,mount_r,z) for a in (90,210,330)]
        self.shared_mounts = self.cradle_mounts = self.cover_mounts = mounts
        entry = p['insert_entry_y']
        pocket_bottom = entry-p['insert_pocket_depth']
        for x,zz in mounts:
            boss = self.ycyl(x,zz,pocket_bottom-p['insert_floor'],entry,p['insert_boss_diameter']/2)
            shell = g.union(shell,boss)
            pilot = self.ycyl(x,zz,pocket_bottom,entry+.01,p['insert_pilot_diameter']/2)
            mouth = g.cylinder((x,entry-.3,zz),(x,entry+.01,zz),
                               p['insert_pilot_diameter']/2,p['insert_pilot_diameter']/2+.3)
            shell = g.cut(shell,pilot,mouth)
            # Flat clamp pad bridges cover -> retainer tab -> cradle tab -> boss.
            # Flat under-head seat is 10 mm behind insert entry for M3 x 16.
            pad = self.ycyl(x,zz,p['retainer_tab_rear_y'],p['screw_seat_y']+3.3,4.1)
            cover = g.union(cover,pad)
            cover = g.cut(cover,self.ycyl(x,zz,7,25,p['screw_clearance']/2),
                          self.ycyl(x,zz,p['screw_seat_y'],25,3.1))
            # Axial slip channel for the tabs and pad during rear assembly.
            shell = g.cut(shell,self.ycyl(x,zz,entry,25,4.3))
        cover_mounts = mounts
        # Locator flange is relieved around the screw bosses.
        flange = self.ring(25.15,23.8,9.1,11.5)
        for x,zz in cover_mounts:
            flange = g.cut(flange,self.ycyl(x,zz,8,12,4.3))
        cover = g.union(cover,flange)
        for x in (-4,0,4):
            cover = g.cut(cover,g.capsule((x,14,z+15),(x,24,z+15),.85),
                          g.box((x,19,z+15),(1.7,14,5.2)))

        # Screen cassette: front perimeter stop, adjustable location sleeve,
        # rear ring and three small PCB-edge lands. No PCB mounting holes.
        # The sleeve needs a real wall: its outside lies in a larger counterbore.
        cradle_outer = cavity_r+1.3
        shell = g.cut(shell,self.ycyl(0,z,-13.01,25,cradle_outer+.2))
        cradle = self.ring(cradle_outer,cavity_r-.01,-13.7,-9.7)
        rim_inner = max(p['display_face_diameter']/2+.4, p['circular_assembly_diameter']/2-.3)
        cradle = g.union(cradle,self.ring(cradle_outer,rim_inner,-13.7,-13.3))
        retainer = self.ring(cradle_outer,17.75,-6.7,-5.3)
        for angle in p['retainer_land_angles_deg']:
            x,zz = radial(angle,p['circular_assembly_diameter']/2-.35,z)
            pad_end = p['display_front_y']+p['measured_stack_depth']+p['pcb_retainer_axial_gap']
            # Only the outer 0.5 mm of the PCB radius is eligible for contact.
            land = self.ycyl(x,zz,pad_end,-6.6,.65)
            land = g.intersect(land,self.ring(p['circular_assembly_diameter']/2+.1,
                              p['circular_assembly_diameter']/2-p['retainer_land_width'],pad_end-.1,-6.5))
            retainer = g.union(retainer,land)
        # Stagger the two spine sets around each post, outside the fitted PCB.
        # This avoids routing a spine through the enlarged insert boss.
        cradle_arm_y = (entry+p['cradle_tab_rear_y'])/2
        retainer_arm_y = (p['cradle_tab_rear_y']+p['retainer_tab_rear_y'])/2
        for angle,(x,zz) in zip((90,210,330),mounts):
            xi,zi = radial(angle+20,cradle_outer,z)
            xr,zr = radial(angle-20,cradle_outer,z)
            spine = g.capsule((xi,-11.1,zi),(xi,cradle_arm_y,zi),.9)
            spine = g.clip(spine,1,upper=p['cradle_tab_rear_y'])
            arm = g.capsule((xi,cradle_arm_y,zi),(x,cradle_arm_y,zz),1.4)
            arm = g.clip(arm,1,entry,p['cradle_tab_rear_y'])
            arm = g.cut(arm,self.ycyl(0,z,3,7,19.3))
            tab = self.ycyl(x,zz,entry,p['cradle_tab_rear_y'],4.1)
            cradle = g.union(cradle,spine,arm,tab)
            rear_spine = g.capsule((xr,-5.5,zr),(xr,retainer_arm_y,zr),1.0)
            rear_spine = g.clip(rear_spine,1,upper=p['retainer_tab_rear_y'])
            rear_arm = g.capsule((xr,retainer_arm_y,zr),(x,retainer_arm_y,zz),1.4)
            rear_arm = g.clip(rear_arm,1,p['cradle_tab_rear_y'],p['retainer_tab_rear_y'])
            rear_tab = self.ycyl(x,zz,p['cradle_tab_rear_y'],p['retainer_tab_rear_y'],4.1)
            retainer = g.union(retainer,rear_spine,rear_arm,rear_tab)
            # Independent axial removal, with 0.25 mm around cradle spines.
            retainer = g.cut(retainer,self.ycyl(xi,zi,-8,8,1.15))
            # Rear ring also passes the cradle arm during insertion. Relieve
            # that path only outside the preserved board-contact envelope.
            relief = g.capsule((xi,-5.8,zi),(x,-5.8,zz),1.65)
            relief = g.cut(relief,self.ycyl(0,z,-9,-3,19.05))
            retainer = g.cut(retainer,relief)
            cradle = g.cut(cradle,self.ycyl(x,zz,4,8,p['screw_clearance']/2))
            retainer = g.cut(retainer,self.ycyl(x,zz,4,8,p['screw_clearance']/2))
        connector_cut = g.box((0,-9,z-21),(p['usb_board_slot_width'],14,13))
        cradle = g.cut(cradle,connector_cut)
        retainer = g.cut(retainer,connector_cut)

        # Decorative bezel locates outside the screen, not on the glass.
        bezel = self.ring(p['bezel_outer_diameter']/2,p['bezel_opening']/2,
                          p['front_plane_y']-.2-p['bezel_thickness'],p['front_plane_y']-.2)
        bezel = g.cut(bezel,self.ycyl(0,z,-13.9,-12.5,cradle_outer+.2))
        for angle in (30,150,270):
            x,zz = radial(angle,21.5,z)
            peg = self.ycyl(x,zz,-13.25,-10.0,1.0)
            bezel = g.union(bezel,peg)
            shell = g.cut(shell,self.ycyl(x,zz,-13.4,-9.7,1.2))

        # Ear domes with two orientation pegs each.
        for sign,label in [(-1,'left'),(1,'right')]:
            ear = g.ellipsoid((sign*28.4,1,z),(7.6,8,10))
            ear = g.clip(ear,0,27.4,40) if sign>0 else g.clip(ear,0,-40,-27.4)
            # A small flat shell seat avoids intentional interference.
            seat = g.cylinder((sign*27.2,1,z),(sign*40,1,z),10.3)
            shell = g.cut(shell,seat)
            for dz in (-2.5,2.5):
                peg = g.cylinder((sign*24.3,1,z+dz),(sign*27.5,1,z+dz),p['peg_diameter']/2)
                hole = g.cylinder((sign*23.9,1,z+dz),(sign*28,1,z+dz),p['peg_diameter']/2+p['peg_radial_clearance'])
                ear = g.union(ear,peg)
                shell = g.cut(shell,hole)
            self.add(f'ear_{label}',ear,'teal',(0,sign*90,0),'Flat inner face on bed; light support under pegs.')

        # Foot pads retain a continuous white rim and stand on the base plane.
        for x,label in [(-11,'left'),(11,'right')]:
            pad = g.clip(g.ellipsoid((x,-18.5,8),(8.1,2.3,8.1)),1,upper=-18.5)
            pad = g.clip(pad,2,lower=0)
            shell = g.cut(shell,self.ycyl(x,8,-25,-18.3,8.35))
            for dx in (-3,3):
                pad = g.union(pad,self.ycyl(x+dx,8,-18.6,-15.5,1.5))
                shell = g.cut(shell,self.ycyl(x+dx,8,-19,-15.2,1.7))
            self.add(f'foot_pad_{label}',pad,'teal',(-90,0,0),'Flat back down; pegs need localized support or print on curved front.')

        # Arms and hand tips have a shared flat assembly plane.
        wave = g.union(g.ellipsoid((21.0,-1,24),(5,5,5)),
                       g.capsule((22,-1,25),(28,-1,33),4.5),
                       g.capsule((28,-1,33),(31,-1,38.5),4))
        wave = g.clip(wave,2,upper=38.8)
        down = g.union(g.ellipsoid((-21,-1,24),(5,5,5)),
                       g.capsule((-22,-1,23),(-25,-4,17),4.5))
        down = g.clip(down,2,lower=16.5)
        hands = [('waving',wave,(32,-1,42),38.8,1),
                 ('resting',down,(-25,-4,14),16.5,-1)]
        for label,arm,center,plane,sign in hands:
            tip = g.ellipsoid(center,(4.5,4.5,5))
            tip = g.clip(tip,2,lower=plane+.2) if sign>0 else g.clip(tip,2,upper=plane-.2)
            px,py = center[:2]
            peg = g.cylinder((px,py,plane-sign*2.8),(px,py,plane+sign*.5),1.5)
            tip = g.union(tip,peg)
            hole = g.cylinder((px,py,plane-sign*3.1),(px,py,plane+sign*.8),1.7)
            arm = g.cut(arm,hole)
            # Carve the exact joint into the torso; two locating pins prevent rotation.
            shell = g.cut(shell,arm)
            sx = 1 if label=='waving' else -1
            for dz in (-1.8,1.8):
                peg = g.cylinder((sx*16,-1,24+dz),(sx*22,-1,24+dz),1.3)
                arm = g.union(arm,peg)
                shell = g.cut(shell,g.cylinder((sx*15.7,-1,24+dz),(sx*22.3,-1,24+dz),1.5))
            self.add(f'arm_{label}',arm,'white',(90,0,0),'Arm on its broad side, local supports at the shoulder pins.')
            self.add(f'hand_{label}',tip,'charcoal',(0,0,0) if sign>0 else (180,0,0),'Joint face toward bed; support the locating pin.')

        scarf_outer = g.ellipsoid((0,0,32),(23,19,3.5))
        # Elliptical inner bore constructed by stretching a unit cylinder.
        # An ellipsoid with a long Z radius approximates the opening smoothly.
        scarf_inner = g.ellipsoid((0,0,32),(15.8,13.8,100))
        scarf = g.cut(scarf_outer,scarf_inner)
        tail = g.capsule((-20,8,31),(-25,9,19),2.8)
        scarf = g.union(scarf,tail)
        scarf = g.cut(scarf,usb)
        # Leave the collar open at the back so it cannot block the plug's
        # insertion path when the service cover is removed.
        scarf = g.cut(scarf,g.box((-1.25,17,32),(25.4,18,12)))
        cover = g.cut(cover,scarf)
        bezel = g.cut(bezel,usb)
        shell = g.cut(shell,scarf)
        # The raised shoulder is trimmed to the collar's separate mating surface.
        self.parts['arm_waving']=(g.cut(self.parts['arm_waving'][0],scarf),'white')
        self.add('scarf',scarf,'teal',(0,0,0),'Scarf horizontal, localized support under the tail; glue after the board fit trial.')

        stem = g.cylinder((0,0,84.5),(-2,0,93),1.9,1.5)
        stem = g.union(stem,g.cylinder((0,0,82),(0,0,85),1.5))
        shell = g.cut(shell,stem,g.cylinder((0,0,81.7),(0,0,85.5),1.7))
        ball = g.ellipsoid((-2,0,95),(5,5,5))
        ball = g.cut(ball,stem,g.cylinder((-1.7,0,89),(-2,0,93.4),1.7))
        self.add('antenna_stem',stem,'charcoal',(0,90,0),'Print on side with support; cosmetic antenna only.')
        self.add('antenna_ball',ball,'teal',(180,0,0),'Socket toward bed, with localized support.')

        # Clearance for a rear-mounted flexible antenna; insertion through back.
        shell = g.cut(shell,g.box((0,10,20),(20,2,7)))
        self.antenna_reserve = g.box((0,10,20),(20,2,7))

        # Continue the rear hatch into the torso: otherwise the neck bridge
        # would surround the USB overmould even with the head cover removed.
        # Transfer the matching outer material to the detachable cover.
        service_piece = g.box((-1.25,10.1,31.15),(25,29.8,28.3))
        tongue = g.intersect(shell,service_piece)
        brace = g.capsule((0,13,29),(0,13,36),2.5)
        cover = g.cut(g.union(cover,tongue,brace),scarf,usb)
        service_opening = g.box((-1.25,10.0,31.15),(25.4,30.0,28.7))
        shell = g.cut(shell,service_opening)

        # Seat independently removable parts in the front shell. This also
        # trims the neck bridge where it meets the lower bezel and USB tab.
        # Rear tab channels already clear the mounting tabs. Avoid a
        # coincident subtraction at their load-bearing boss faces.
        cassette_relief = g.union(g.clip(cradle,1,upper=entry-.01),
                                  g.clip(retainer,1,upper=entry-.01))
        shell = g.cut(shell,cover,bezel,cassette_relief,
                      self.parts['hand_waving'][0],self.parts['hand_resting'][0])
        tab_clearance = g.box((0,-9.5,self.port_z+3.5),
                             (p['usb_board_slot_width'],10,7.6))
        shell = g.cut(shell,tab_clearance)
        # Clearance between the small land tips and cassette support ribs.
        cradle = g.cut(cradle,retainer)

        self.add('front_shell',shell,'white',(90,0,0),'Front toward bed; support the face annulus and curved torso. Keep support out of insert bores.')
        self.add('rear_cover',cover,'white',(-90,0,0),'Open side upward; supports beneath the convex outside, avoid insert mating pads.')
        self.add('screen_bezel',bezel,'charcoal',(90,0,0),'Front ring face on bed; locating pegs upward.')
        self.add('board_cradle',cradle,'white',(90,0,0),'Front rim down, support mounting arms; first fit-test part.')
        self.add('board_retainer',retainer,'white',(-90,0,0),'R2 rear tabs down, PCB-edge lands upward; support under the elevated ring and arms, keep contact lands clear.')

        # Visual keepouts are NOT printable electronics models or hole patterns.
        display = self.ycyl(0,z,p['display_front_y'],p['display_front_y']+p['measured_stack_depth'],p['circular_assembly_diameter']/2)
        usb_tab = g.box((0,p['display_front_y']+p['measured_stack_depth']/2,self.port_z+3),
                            (p['usb_flare_width'],p['measured_stack_depth'],6))
        socket_depth = p['usb_socket_rear_depth']-p['measured_stack_depth']
        socket = g.box((self.socket_x,self.socket_y,self.port_z+1.5),
                       (p['usb_socket_width'],socket_depth,3))
        self.socket_reference = socket
        self.references['usb_socket_REFERENCE_ONLY']=(socket,'charcoal')
        display = g.union(display,usb_tab,socket)
        self.references['board_envelope_REFERENCE_ONLY']=(display,'pcb')
        face = self.ycyl(0,z,p['display_front_y']-.03,p['display_front_y']+.04,p['display_face_diameter']/2)
        self.references['screen_REFERENCE_ONLY']=(face,'screen')
        self.references['usb_plug_clearance_REFERENCE_ONLY']=(self.plug_clearance,'charcoal')
        self.references['usb_cable_clearance_REFERENCE_ONLY']=(self.cable_path,'charcoal')
        return self

    def coupons(self):
        """Exact assembly sections, not a loose unregistered USB gauge."""
        p,g=self.p,self.g
        frame = g.clip(self.parts['front_shell'][0],2,lower=31)
        rear = g.clip(self.parts['rear_cover'][0],2,lower=31)
        self.fixture_assembly = {'r2_front_usb_stack_fixture':frame,
                                 'r2_rear_cover_section':rear}
        tests = {'r2_front_usb_stack_fixture':g.rotate(frame,(90,0,0)),
                 'r2_rear_cover_section':g.rotate(rear,(-90,0,0))}
        # Five isolated round bosses on a common base preserve real boss walls.
        coupon = g.box((0,0,.75),(61,15,1.5))
        for i,d in enumerate((4.,4.1,4.2,4.3,4.4)):
            x = -24+i*12
            boss = g.cylinder((x,0,0),(x,0,8.3),p['insert_boss_diameter']/2)
            coupon = g.union(coupon,boss)
            coupon = g.cut(coupon,g.cylinder((x,0,1.5),(x,0,8.4),d/2),
                           g.cylinder((x,0,8),(x,0,8.4),d/2,d/2+.4))
            for j in range(i+1):
                coupon = g.cut(coupon,g.box((x-2+j,-6,1.3),(.45,1.6,.5)))
        coupon = g.cut(coupon,g.box((-30.5,-7.5,1),(2,2,4)))
        tests['r2_insert_coupon_4.0_to_4.4'] = coupon
        return tests


from build_robot import export


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--backend',choices=['manifold','cadquery'],default='manifold')
    a.add_argument('--parameters',type=Path,default=Path(__file__).with_name('parameters_r2.json'))
    a.add_argument('--output',type=Path,default=ROOT/'output'/'revision-2')
    args=a.parse_args()
    p=json.loads(args.parameters.read_text())
    if p['bezel_opening']<p['display_face_diameter']+.2:
        raise ValueError('Bezel would cover the measured display face')
    model=Model(p,args.backend).build()
    export(model,args.output)


if __name__=='__main__':
    main()
