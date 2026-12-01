#!/usr/bin/env python3
"""Parametric robot enclosure. Coordinates: X right, Y rear, Z up; all mm.

Run: python3 cad/build_robot.py --backend manifold
Or:  python3 cad/build_robot.py --backend cadquery --output output/analytic
The same constructive geometry is used by both backends. Only the offline
Manifold backend has been exercised in the delivered prototype.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

from geometry import Geometry, radial
from step_faceted import write_step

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
        # Side drawing: the USB housing spans roughly 3.10..6.40 mm
        # behind the front datum, so its center is at 4.75 mm.
        cy = p['display_front_y'] + 4.75
        plug_bottom = port_z - p['usb_plug_length']
        plug = g.box((0,cy,(port_z+plug_bottom)/2),
                     (p['usb_plug_width']+.6,p['usb_plug_depth']+.6,p['usb_plug_length']+1))
        r = p['usb_bend_radius']
        cr = p['usb_cable_diameter']/2 + .8
        path = []
        previous = (0,cy,plug_bottom)
        for t in np.linspace(0,math.pi/2,13)[1:]:
            current = (0, cy+r*(1-math.cos(t)), plug_bottom-r*math.sin(t))
            path.append(g.capsule(previous,current,cr))
            previous = current
        path.append(g.capsule(previous,(0,26,previous[2]),cr))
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

        # Three short front bosses support a removable two-piece cassette.
        mount_r = 23.0
        mounts = [radial(a,mount_r,z) for a in (90,210,330)]
        self.cradle_mounts = mounts
        for x,zz in mounts:
            boss = self.ycyl(x,zz,-14,-8.5,2.9)
            boss = g.intersect(boss,outer)
            shell = g.union(shell,boss)
            shell = g.cut(shell,self.ycyl(x,zz,-8.5-p['insert_pocket_depth'],-8.4,p['insert_pilot_diameter']/2),
                          self.ycyl(x,zz,-12.1,-8.3,.9))

        # Four independent cover bosses, outside the PCB and component depth.
        cover_mounts = [(x,z+dz) for x in (-16,16) for dz in (-16,16)]
        self.cover_mounts = cover_mounts
        for x,zz in cover_mounts:
            rr = math.hypot(x,zz-z)
            end = (x/rr*27.3,6, z+(zz-z)/rr*27.3)
            web = g.capsule((x,6,zz),end,2.4)
            boss = g.union(self.ycyl(x,zz,4,12,3.1),web)
            boss = g.intersect(boss,outer)
            shell = g.union(shell,boss)
            shell = g.cut(shell,self.ycyl(x,zz,12-p['insert_pocket_depth'],12.1,p['insert_pilot_diameter']/2),
                          self.ycyl(x,zz,7.0,12.2,.9))
            # Pad beneath curved cap provides a defined local screw seat.
            pad = g.intersect(self.ycyl(x,zz,12.2,18,3.0),outer)
            cover = g.union(cover,pad)
            cover = g.cut(cover,self.ycyl(x,zz,9,25,p['screw_clearance']/2),
                          self.ycyl(x,zz,14.6,25,2.1))
        # Locator flange is relieved around the screw bosses.
        flange = self.ring(25.15,23.8,9.1,11.5)
        for x,zz in cover_mounts:
            flange = g.cut(flange,self.ycyl(x,zz,8,12,3.35))
        cover = g.union(cover,flange)
        for x in (-4,0,4):
            cover = g.cut(cover,g.capsule((x,14,z+15),(x,24,z+15),.85),
                          g.box((x,19,z+15),(1.7,14,5.2)))

        # Screen cassette: front perimeter stop, adjustable location sleeve,
        # rear ring and three small PCB-edge lands. No PCB mounting holes.
        # The sleeve needs a real wall: its outside lies in a larger counterbore.
        cradle_outer = cavity_r+1.3
        shell = g.cut(shell,self.ycyl(0,z,-13.01,-9.3,cradle_outer+.2))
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
        for x,zz in mounts:
            # Radial mounting arms at two axial stations with clearance between.
            xi,zi = x/mount_r*20.2,z+(zz-z)/mount_r*20.2
            arm = g.capsule((xi,-7.6,zi),(x,-7.6,zz),1.3)
            arm = g.clip(arm,1,-8.3,-6.9)
            # Axial support spine stays outside the PCB edge.
            spine = g.capsule((xi,-11.1,zi),(xi,-7.5,zi),.65)
            cradle = g.union(cradle,arm,spine,self.ycyl(x,zz,-8.3,-6.9,2.5))
            rear_arm = g.capsule((xi,-5.8,zi),(x,-5.8,zz),1.3)
            rear_arm = g.clip(rear_arm,1,-6.7,-5.3)
            retainer = g.union(retainer,rear_arm,self.ycyl(x,zz,-6.7,-5.3,2.5))
            cradle = g.cut(cradle,self.ycyl(x,zz,-9,-4,p['screw_clearance']/2))
            retainer = g.cut(retainer,self.ycyl(x,zz,-9,-4,p['screw_clearance']/2))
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
        scarf = g.cut(scarf,g.box((0,17,32),(20,18,12)))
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
        service_piece = g.box((0,10.1,31.15),(19,29.8,28.3))
        tongue = g.intersect(shell,service_piece)
        brace = g.capsule((0,13,29),(0,13,36),2.5)
        cover = g.cut(g.union(cover,tongue,brace),scarf,usb)
        service_opening = g.box((0,10.0,31.15),(19.4,30.0,28.7))
        shell = g.cut(shell,service_opening)

        # Seat independently removable parts in the front shell. This also
        # trims the neck bridge where it meets the lower bezel and USB tab.
        shell = g.cut(shell,cover,bezel,cradle,retainer,
                      self.parts['hand_waving'][0],self.parts['hand_resting'][0])
        tab_clearance = g.box((0,-9.5,self.port_z+3.5),
                             (p['usb_board_slot_width'],10,7.6))
        shell = g.cut(shell,tab_clearance)
        # Clearance between the small land tips and cassette support ribs.
        cradle = g.cut(cradle,retainer)

        self.add('front_shell',shell,'white',(90,0,0),'Front toward bed; support the face annulus and curved torso. Keep support out of insert bores.')
        self.add('rear_cover',cover,'white',(-90,0,0),'Open side upward; supports beneath the convex outside, avoid insert mating pads.')
        self.add('screen_bezel',bezel,'charcoal',(90,0,0),'Front ring face on bed; locating pegs upward.')
        self.add('board_cradle',cradle,'white',(-90,0,0),'Front rim down, support mounting arms; first fit-test part.')
        self.add('board_retainer',retainer,'white',(90,0,0),'Rear face down, PCB-edge lands upward.')

        # Visual keepouts are NOT printable electronics models or hole patterns.
        display = self.ycyl(0,z,p['display_front_y'],p['display_front_y']+p['measured_stack_depth'],p['circular_assembly_diameter']/2)
        usb_tab = g.box((0,-10.5,self.port_z+3),(14.5,3.1,6))
        display = g.union(display,usb_tab)
        self.references['board_envelope_REFERENCE_ONLY']=(display,'pcb')
        face = self.ycyl(0,z,p['display_front_y']-.03,p['display_front_y']+.04,p['display_face_diameter']/2)
        self.references['screen_REFERENCE_ONLY']=(face,'screen')
        self.references['usb_plug_clearance_REFERENCE_ONLY']=(self.plug_clearance,'charcoal')
        self.references['usb_cable_clearance_REFERENCE_ONLY']=(self.cable_path,'charcoal')
        return self

    def coupons(self):
        p,g,z=self.p,self.g,self.z
        tests={}
        # A local front annulus exercises the exact shell/cassette interface.
        outer = self.ycyl(0,z,-13,-8.5,25.5)
        bore = self.ycyl(0,z,-14,-8, max(p['circular_assembly_diameter'],p['board_upright_width'])/2+p['board_radial_clearance']+1.5)
        frame = g.cut(outer,bore)
        for x,zz in self.cradle_mounts:
            boss=self.ycyl(x,zz,-13,-8.5,2.9)
            frame=g.union(frame,boss)
            frame=g.cut(frame,self.ycyl(x,zz,-8.5-p['insert_pocket_depth'],-8.4,p['insert_pilot_diameter']/2))
        for angle in (30,150,270):
            x,zz=radial(angle,21.5,z)
            frame=g.cut(frame,self.ycyl(x,zz,-13.4,-9.7,1.2))
        tests['fit_frame']=frame
        for diameter in (35.93,36.23,36.53):
            tests[f'bezel_opening_{diameter:.2f}']=self.ring(22.6,diameter/2,-2,0,z=0)
        # Asymmetric corner identifies the 2.8 mm end; one center hole is nominal 3.0.
        block=g.box((0,0,3),(38,12,6))
        for i,d in enumerate((2.8,2.9,3.0,3.1,3.2)):
            x=-14+i*7
            block=g.cut(block,g.cylinder((x,0,2.7),(x,0,7),d/2))
            # Count marks 1..5 along the edge survive without a font dependency.
            for j in range(i+1):
                block=g.cut(block,g.box((x-1.6+j*.8,-4,5.7),(.35,1.6,.7)))
        block=g.cut(block,g.box((-19,-6,3),(2,2,8)))
        tests['insert_coupon_2.8_to_3.2']=block
        gauge=g.box((0,0,2),(30,24,4))
        gauge=g.cut(gauge,g.box((0,0,2),(p['usb_plug_width']+.6,p['usb_plug_depth']+.6,8)))
        tests['usb_plug_gauge']=gauge
        return tests


def print_mesh(mesh, angles):
    """Return a separate plate-oriented mesh; assembly exports stay untouched."""
    import trimesh
    m=mesh.copy()
    for axis,angle in zip(np.eye(3),angles):
        if angle:
            m.apply_transform(trimesh.transformations.rotation_matrix(math.radians(angle),axis))
    m.apply_translation((-m.bounds[0,0],-m.bounds[0,1],-m.bounds[0,2]))
    return m


def export(model, output):
    g,p=model.g,model.p
    output.mkdir(parents=True,exist_ok=True)
    for sub in ['stl','step','assembly_stl','fit_tests','previews']:
        (output/sub).mkdir(exist_ok=True)
    color=lambda key:p['colors'][key]
    records=[]; assembly=[]
    for name,(shape,key) in model.parts.items():
        mesh=g.mesh(shape)
        components=mesh.split(only_watertight=False)
        if not mesh.is_watertight or not mesh.is_winding_consistent or len(components)!=1 or mesh.volume<=0:
            raise RuntimeError(f"Invalid printable part {name}: closed={mesh.is_watertight}, components={len(components)}, volume={mesh.volume}")
        mesh.export(output/'assembly_stl'/f'{name}.stl')
        plate=print_mesh(mesh,model.print_rotations[name])
        plate.export(output/'stl'/f'{name}.stl')
        if g.backend=='cadquery':
            # CadQuery Assembly.export preserves colors in STEP.
            # https://cadquery.readthedocs.io/en/latest/importexport.html#exporting-assemblies
            a=g.lib.Assembly(name=name)
            a.add(shape,name=name,color=g.lib.Color(*[int(color(key)[i:i+2],16)/255 for i in (1,3,5)]))
            a.export(str(output/'step'/f'{name}.step'))
        else:
            write_step(output/'step'/f'{name}.step',[(name,mesh,color(key))])
        assembly.append((name,mesh,color(key)))
        records.append(dict(name=name,color=key,volume_mm3=round(mesh.volume,3),triangles=len(mesh.faces),
                            assembly_bounds_mm=mesh.bounds.tolist(),print_dimensions_mm=plate.extents.tolist(),
                            print_rotation_deg=list(model.print_rotations[name]),print_note=model.notes[name]))
    if g.backend=='cadquery':
        assy=g.lib.Assembly(name='robot_fit_prototype')
        for name,(shape,key) in model.parts.items():
            assy.add(shape,name=name,color=g.lib.Color(*[int(color(key)[i:i+2],16)/255 for i in (1,3,5)]))
        assy.export(str(output/'robot_assembly.step'))
    else:
        write_step(output/'robot_assembly.step',assembly)
    for name,shape in model.coupons().items():
        mesh=g.mesh(shape)
        if not mesh.is_watertight or len(mesh.split(only_watertight=False))!=1:
            raise RuntimeError(f'Invalid fit coupon: {name}')
        rotation=(-90,0,0) if name=='fit_frame' else ((90,0,0) if name.startswith('bezel_') else (0,0,0))
        print_mesh(mesh,rotation).export(output/'fit_tests'/f'{name}.stl')
    for name in ('board_cradle','board_retainer','screen_bezel'):
        import shutil
        shutil.copy2(output/'stl'/f'{name}.stl',output/'fit_tests'/f'{name}.stl')
    for name,(shape,key) in model.references.items():
        g.mesh(shape).export(output/'assembly_stl'/f'{name}.stl')
    all_vertices=np.vstack([m.vertices for _,m,_ in assembly])
    manifest=dict(backend=g.backend,analytic_backend_tested=False,
                  step_representation='FACETED_BREP' if g.backend=='manifold' else 'analytic/spline BREP',
                  units='mm',assembly_bounds_mm=[all_vertices.min(0).tolist(),all_vertices.max(0).tolist()],
                  parameters=p,parts=records,cable_exit_center_z=model.cable_exit_z,
                  physical_fit_verified=False)
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    with (output/'parts.csv').open('w') as f:
        writer=csv.writer(f);writer.writerow(['part','color','quantity','volume_cm3','print_orientation_note'])
        for r in records:
            writer.writerow([r['name'],r['color'],1,round(r['volume_mm3']/1000,3),r['print_note']])
    print(f'Exported {len(records)} printable parts to {output}',flush=True)


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--backend',choices=['manifold','cadquery'],default='manifold')
    a.add_argument('--parameters',type=Path,default=Path(__file__).with_name('parameters.json'))
    a.add_argument('--output',type=Path,default=ROOT/'output')
    args=a.parse_args()
    p=json.loads(args.parameters.read_text())
    if p['bezel_opening']<p['display_face_diameter']+.2:
        raise ValueError('Bezel would cover the measured display face')
    model=Model(p,args.backend).build()
    export(model,args.output)


if __name__=='__main__':
    main()
