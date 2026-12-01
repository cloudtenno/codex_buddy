#!/usr/bin/env python3
"""Render R4 assembly diagrams from actual meshes; no model files are modified."""
import json
from pathlib import Path

import numpy as np
from PIL import Image
import vtk

from build_robot_r4 import Model,ROOT
from render_robot import actor_from_poly,rasterize

OUT=ROOT/'output/pdf/assembly-guide-assets'
MODELOUT=ROOT/'output/revision-4'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    m=Model(json.loads((ROOT/'cad/parameters_r4.json').read_text())).build()
    p=m.p
    meta={}
    custom={
        'torso_cut':m.g.clip(m.parts['front_shell'][0],2,upper=36),
        'head_cut':m.g.clip(m.parts['front_shell'][0],2,lower=40),
        'top_cut':m.g.clip(m.parts['front_shell'][0],2,lower=82),
        'body_cutaway':m.g.clip(m.parts['front_shell'][0],0,lower=m.socket_x+1),
    }
    for name,shape in custom.items():m.g.mesh(shape).export(OUT/f'{name}.stl')

    def scene(name,items,direction=(1,-3,1.2)):
        # items: (mesh-name, translated assembly offset, optional color)
        renderer=vtk.vtkRenderer();bounds=[];actors=[]
        for part,offset,color in items:
            path=OUT/f'{part}.stl' if part in custom else MODELOUT/'assembly_stl'/f'{part}.stl'
            reader=vtk.vtkSTLReader();reader.SetFileName(str(path));reader.Update()
            if color is None:
                key=m.parts[part][1] if part in m.parts else ('pcb' if 'board_' in part else 'charcoal')
                color=p['colors'][key]
            actor=actor_from_poly(reader.GetOutput(),color)
            lohi=np.array(reader.GetOutput().GetBounds()).reshape(3,2).T+np.array(offset)
            bounds.append(lohi);actors.append((actor,np.array(offset,float)))
        lo=np.min([b[0] for b in bounds],axis=0);hi=np.max([b[1] for b in bounds],axis=0)
        focus=(lo+hi)/2;target=np.array([0.,0.,48.]);shift=target-focus
        w=np.array(direction,dtype=float);w/=np.linalg.norm(w)
        u=np.cross([0.,0.,1.],w);u/=np.linalg.norm(u);v=np.cross(w,u)
        basis=np.array([u,v,w])
        corners=np.array([[x,y,z] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])])
        q=(corners-focus)@basis.T
        scale=max(np.max(np.abs(q[:,1])),np.max(np.abs(q[:,0]))*1050/900)*1.13
        scale=max(scale,3.)
        for actor,offset in actors:
            actor.SetPosition(*(offset+shift));renderer.AddActor(actor)
        path=OUT/f'{name}.png'
        rasterize(renderer,path,target+w*250,scale,False)
        im=Image.open(path).convert('RGB');a=np.asarray(im)
        mask=np.any(np.abs(a.astype(int)-np.array([248,250,251]))>12,axis=2)
        yy,xx=np.where(mask)
        if not len(xx):raise ValueError('Empty diagram '+name)
        margin=28;crop=[max(0,int(xx.min())-margin),max(0,int(yy.min())-margin),
                        min(im.width,int(xx.max())+margin+1),min(im.height,int(yy.max())+margin+1)]
        im.crop(crop).save(path)
        meta[name]={'focus':focus.tolist(),'basis':basis.tolist(),'factor':1050/(2*scale),
                    'crop':crop,'size':list(Image.open(path).size)}
        print('Rendered',name,flush=True)

    # Inventory uses isolated actual parts, preserving their real geometry.
    for name in m.parts:
        d=(1,-3,1.2)
        if name=='ear_right':d=(-3,-2,1)
        if name=='ear_left':d=(3,-2,1)
        if name.startswith('foot_pad'):d=(0,3,1.2)
        if name=='screen_bezel':d=(0,3,1.2)
        scene('part_'+name,[(name,(0,0,0),None)],d)
    scene('body_rear',[('front_shell',(0,0,0),None)],(0,3,1.1))
    scene('scarf_fit',[('torso_cut',(0,0,0),'#EEE9E4'),('scarf',(0,0,0),None)],(1,-3,1.8))
    scene('hand_waving_joint',[('arm_waving',(0,0,0),None),('hand_waving',(0,0,8),None)],(1,-3,1.35))
    scene('hand_resting_joint',[('arm_resting',(0,0,0),None),('hand_resting',(0,0,-8),None)],(1,-3,-1.35))
    scene('shoulders',[('torso_cut',(0,0,0),'#EEE9E4'),('arm_waving',(9,0,0),None),
                       ('hand_waving',(9,0,0),None),('arm_resting',(-9,0,0),None),
                       ('hand_resting',(-9,0,0),None)],(1,-3,1.0))
    scene('antenna',[('top_cut',(0,0,0),'#EEE9E4'),('antenna_stem',(0,0,5),None),
                     ('antenna_ball',(0,0,10),None)],(1,-3,1.6))
    scene('board_insert',[('front_shell',(0,0,0),'#EEE9E4'),
                         ('board_envelope_REFERENCE_ONLY',(0,18,0),'#C5A653'),
                         ('usb_plug_clearance_REFERENCE_ONLY',(0,18,0),'#414A50')],(-1,3,1.3))
    scene('cable_route',[('body_cutaway',(0,0,0),'#EEE9E4'),
                         ('board_envelope_REFERENCE_ONLY',(0,0,0),'#C5A653'),
                         ('usb_plug_clearance_REFERENCE_ONLY',(0,0,0),'#414A50'),
                         ('usb_cable_clearance_REFERENCE_ONLY',(0,0,0),'#414A50')],(-2,3,1.25))
    scene('retainer_cover',[('front_shell',(0,0,0),'#EEE9E4'),
                          ('board_envelope_REFERENCE_ONLY',(0,0,0),'#C5A653'),
                          ('board_retainer',(0,15,0),None),('rear_cover',(0,33,0),None)],(-1.8,3,1.4))
    scene('bezel_fit',[('head_cut',(0,0,0),'#EEE9E4'),('screen_bezel',(0,-12,0),None)],(1,-3,1.25))
    scene('rear_cover_alone',[('rear_cover',(0,0,0),None)],(-1,-3,1.1))
    (OUT/'views.json').write_text(json.dumps(meta,indent=2)+'\n')


if __name__=='__main__':main()
