#!/usr/bin/env python3
"""CPU-render the exported STL geometry; no display server is required.

VTK computes split normals and screen illustration geometry; NumPy performs
depth-buffered rasterization. Screen graphics are NOT printable parts.
"""
import argparse
import json
import math
from pathlib import Path

import vtk
import numpy as np
from vtk.util.numpy_support import vtk_to_numpy
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT=Path(__file__).resolve().parents[1]


def rgb(value):
    return tuple(int(value[i:i+2],16)/255 for i in (1,3,5))


def actor_from_poly(poly,color,smooth=True):
    mapper=vtk.vtkPolyDataMapper()
    if smooth:
        normals=vtk.vtkPolyDataNormals();normals.SetInputData(poly)
        normals.SetFeatureAngle(55);normals.SplittingOn();normals.ConsistencyOn();normals.Update()
        mapper.SetInputData(normals.GetOutput())
    else:
        mapper.SetInputData(poly)
    actor=vtk.vtkActor();actor.SetMapper(mapper)
    prop=actor.GetProperty();prop.SetColor(*rgb(color));prop.SetInterpolationToPhong()
    prop.SetAmbient(.24);prop.SetDiffuse(.72);prop.SetSpecular(.22);prop.SetSpecularPower(32)
    return actor


def screen_line(points,color,radius=.65):
    p=vtk.vtkPoints()
    for v in points:p.InsertNextPoint(*v)
    line=vtk.vtkPolyLine();line.GetPointIds().SetNumberOfIds(len(points))
    for i in range(len(points)):line.GetPointIds().SetId(i,i)
    cells=vtk.vtkCellArray();cells.InsertNextCell(line)
    data=vtk.vtkPolyData();data.SetPoints(p);data.SetLines(cells)
    tube=vtk.vtkTubeFilter();tube.SetInputData(data);tube.SetRadius(radius);tube.SetNumberOfSides(16);tube.CappingOn();tube.Update()
    a=actor_from_poly(tube.GetOutput(),color)
    a.GetProperty().SetAmbient(1);a.GetProperty().SetDiffuse(0);a.GetProperty().SetSpecular(0)
    return a


def screen_graphics(renderer,p,mode):
    z=p['head_center_z']; y=p['display_front_y']-.15
    if mode=='face':
        for x in (-7,7):
            pts=[(x+3.0*math.cos(t),y,z+2+3*math.sin(t)) for t in [i*math.pi/24 for i in range(3,22)]]
            renderer.AddActor(screen_line(pts,'#E5FFFF',.7))
            for j in range(3):
                renderer.AddActor(screen_line([(x-2+j*1.7,y,z-3.2),(x-1.2+j*1.7,y,z-1.2)],'#FF969D',.48))
        pts=[(-4,y,z-2),(4,y,z-2)]
        pts += [(4*math.cos(t),y,z-2-4.8*math.sin(t)) for t in [i*math.pi/24 for i in range(25)]]
        pts.reverse()
        points=vtk.vtkPoints()
        for v in pts:points.InsertNextPoint(*v)
        polygon=vtk.vtkPolygon();polygon.GetPointIds().SetNumberOfIds(len(pts))
        for i in range(len(pts)):polygon.GetPointIds().SetId(i,i)
        cells=vtk.vtkCellArray();cells.InsertNextCell(polygon)
        poly=vtk.vtkPolyData();poly.SetPoints(points);poly.SetPolys(cells)
        a=actor_from_poly(poly,'#FF909A',False);a.GetProperty().SetAmbient(1);a.GetProperty().SetDiffuse(0)
        renderer.AddActor(a)
    elif mode=='clock':
        text=vtk.vtkVectorText();text.SetText('13:18');text.Update()
        a=actor_from_poly(text.GetOutput(),'#E5FFFF',False)
        # vtkVectorText is in XY; rotate its local Y into global Z.
        a.RotateX(90);a.SetScale(5.0);a.SetPosition(-9,y,z)
        a.GetProperty().SetAmbient(1);a.GetProperty().SetDiffuse(0)
        renderer.AddActor(a)


def exploded_offset(name):
    if name=='rear_cover':return (0,35,0)
    if name=='screen_bezel':return (0,-27,0)
    if name=='board_cradle':return (0,-13,0)
    if name=='board_retainer':return (0,17,0)
    if name.startswith('ear_'):return (-14 if name.endswith('left') else 14,0,0)
    if name.startswith('foot_pad'):return (0,-13,0)
    if name.startswith('arm_'):return (-10 if name.endswith('resting') else 10,0,0)
    if name.startswith('hand_'):return (-15 if name.endswith('resting') else 15,0,4)
    if name=='antenna_ball':return (0,0,12)
    if name=='antenna_stem':return (0,0,7)
    if name=='scarf':return (-8,-8,-3)
    return (0,0,0)


def rasterize(renderer,path,eye,scale,ground):
    width,height=900,1050
    eye=np.array(eye,float);target=np.array([0.,0.,48.])
    w=eye-target;w/=np.linalg.norm(w)
    u=np.cross([0.,0.,1.],w);u/=np.linalg.norm(u)
    v=np.cross(w,u)
    basis=np.array([u,v,w]);factor=height/(2*scale)
    background=Image.new('RGB',(width,height),'#F8FAFB')
    def project(xyz):
        q=(xyz-target)@basis.T
        q[:,0]=width/2+factor*q[:,0];q[:,1]=height/2-factor*q[:,1]
        return q
    if ground:
        shadow=Image.new('RGBA',(width,height));d=ImageDraw.Draw(shadow)
        for x in (-11,11):
            q=project(np.array([[x,-9,0.]]))[0]
            d.ellipse((q[0]-13*factor,q[1]-3*factor,q[0]+13*factor,q[1]+3*factor),fill=(35,52,61,35))
        shadow=shadow.filter(ImageFilter.GaussianBlur(8))
        background=Image.alpha_composite(background.convert('RGBA'),shadow).convert('RGB')
    pixels=np.asarray(background,dtype=float).copy()/255
    depth=np.full((height,width),-np.inf)
    actors=renderer.GetActors();actors.InitTraversal()
    for index in range(actors.GetNumberOfItems()):
        actor=actors.GetNextActor();actor.GetMapper().Update()
        triangle=vtk.vtkTriangleFilter();triangle.SetInputData(actor.GetMapper().GetInput());triangle.Update()
        data=triangle.GetOutput()
        if data.GetNumberOfPoints()==0:continue
        xyz=vtk_to_numpy(data.GetPoints().GetData()).astype(float)
        mat=np.array([[actor.GetMatrix().GetElement(i,j) for j in range(4)] for i in range(4)])
        xyz=xyz@mat[:3,:3].T+mat[:3,3]
        faces=vtk_to_numpy(data.GetPolys().GetData()).reshape(-1,4)[:,1:]
        normals=data.GetPointData().GetNormals()
        if normals is None:
            normal_filter=vtk.vtkPolyDataNormals();normal_filter.SetInputData(data);normal_filter.Update()
            normals=normal_filter.GetOutput().GetPointData().GetNormals()
        ns=vtk_to_numpy(normals).astype(float)@mat[:3,:3].T
        ns/=np.maximum(np.linalg.norm(ns,axis=1)[:,None],1e-20)
        colors=np.array(actor.GetProperty().GetColor())
        if actor.GetProperty().GetAmbient()>.99:
            shade=np.ones(len(xyz))
        else:
            shade=np.full(len(xyz),.35)
            for direction,weight in [((-1,-2,3),.5),((2,-.5,1.5),.22),((1,2,3),.18)]:
                light=np.array(direction,float);light/=np.linalg.norm(light)
                shade+=weight*np.maximum(0,ns@light)
        vertex_colors=np.clip(colors[None,:]*shade[:,None],0,1)
        q=project(xyz)
        geometric=np.cross(xyz[faces[:,1]]-xyz[faces[:,0]],xyz[faces[:,2]]-xyz[faces[:,0]])
        visible=faces[(geometric@w)>1e-12]
        for tri in visible:
            a,b,c=q[tri]
            x0=max(0,int(math.floor(min(a[0],b[0],c[0]))));x1=min(width-1,int(math.ceil(max(a[0],b[0],c[0]))))
            y0=max(0,int(math.floor(min(a[1],b[1],c[1]))));y1=min(height-1,int(math.ceil(max(a[1],b[1],c[1]))))
            if x0>x1 or y0>y1:continue
            denominator=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
            if abs(denominator)<1e-12:continue
            xx=np.arange(x0,x1+1)[None,:]+.5;yy=np.arange(y0,y1+1)[:,None]+.5
            wa=((b[1]-c[1])*(xx-c[0])+(c[0]-b[0])*(yy-c[1]))/denominator
            wb=((c[1]-a[1])*(xx-c[0])+(a[0]-c[0])*(yy-c[1]))/denominator
            wc=1-wa-wb
            zz=wa*a[2]+wb*b[2]+wc*c[2]
            tile=depth[y0:y1+1,x0:x1+1]
            mask=(wa>=-1e-6)&(wb>=-1e-6)&(wc>=-1e-6)&(zz>tile)
            if not np.any(mask):continue
            tile[mask]=zz[mask]
            ca,cb,cc=vertex_colors[tri]
            colored=wa[...,None]*ca+wb[...,None]*cb+wc[...,None]*cc
            pixels[y0:y1+1,x0:x1+1][mask]=colored[mask]
    Image.fromarray(np.uint8(np.clip(pixels,0,1)*255)).save(path)


def render(output,name,view,mode='face',exploded=False,open_back=False):
    manifest=json.loads((output/'manifest.json').read_text());p=manifest['parameters']
    renderer=vtk.vtkRenderer();renderer.SetBackground(0.975,0.977,0.98)
    for part in manifest['parts']:
        if open_back and part['name']=='rear_cover':continue
        reader=vtk.vtkSTLReader();reader.SetFileName(str(output/'assembly_stl'/(part['name']+'.stl')));reader.Update()
        a=actor_from_poly(reader.GetOutput(),p['colors'][part['color']])
        if exploded:a.SetPosition(*exploded_offset(part['name']))
        renderer.AddActor(a)
    if not exploded:
        reader=vtk.vtkSTLReader();reader.SetFileName(str(output/'assembly_stl'/'screen_REFERENCE_ONLY.stl'));reader.Update()
        screen=actor_from_poly(reader.GetOutput(),p['colors']['screen']);screen.GetProperty().SetSpecular(.45)
        renderer.AddActor(screen)
        if view!='rear':screen_graphics(renderer,p,mode)
        if open_back:
            reader=vtk.vtkSTLReader();reader.SetFileName(str(output/'assembly_stl'/'board_envelope_REFERENCE_ONLY.stl'));reader.Update()
            renderer.AddActor(actor_from_poly(reader.GetOutput(),'#7B642D'))
            for ref in ['usb_plug_clearance_REFERENCE_ONLY','usb_cable_clearance_REFERENCE_ONLY']:
                reader=vtk.vtkSTLReader();reader.SetFileName(str(output/'assembly_stl'/(ref+'.stl')));reader.Update()
                renderer.AddActor(actor_from_poly(reader.GetOutput(),'#30383E'))
    eye=(0,-260,83) if view=='front' else ((-75,240,125) if view=='rear' else (100,-260,140))
    rasterize(renderer,output/'previews'/f'{name}.png',eye,62 if not exploded else 81,not exploded)
    if open_back:
        im=Image.open(output/'previews'/f'{name}.png');d=ImageDraw.Draw(im)
        font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',17)
        d.text((25,1018),'Board and cable shown as clearance proxies; cover removed.',font=font,fill='#52646E')
        im.save(output/'previews'/f'{name}.png')
    print('Rendered',name,flush=True)


def sheet(output):
    canvas=Image.new('RGB',(2400,1500),'#F7F9FA');d=ImageDraw.Draw(canvas)
    font='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    bold='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    title=ImageFont.truetype(bold,42);sub=ImageFont.truetype(font,24);small=ImageFont.truetype(font,21)
    d.text((68,38),'C3 ROBOT  /  FIT PROTOTYPE',font=title,fill='#26343D')
    d.text((68,100),'100 mm tall  ·  USB-C at board bottom  ·  Separate PLA parts',font=sub,fill='#52646E')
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
    d.text((85,1385),'Print the fit tests before the complete enclosure.',font=small,fill='#008C87')
    canvas.save(output/'previews'/'design-sheet.png')


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,default=ROOT/'output');args=ap.parse_args()
    render(args.output,'assembled','quarter')
    render(args.output,'front','front')
    render(args.output,'rear','rear')
    render(args.output,'service','rear',open_back=True)
    render(args.output,'exploded','quarter',exploded=True)
    sheet(args.output)
    print('Rendered assembled, front, rear, service, exploded and design sheet.')
