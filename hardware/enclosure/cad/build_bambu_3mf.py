#!/usr/bin/env python3
"""Arrange the validated robot meshes into single-color Bambu A1 projects.

Source interfaces checked 2026-11-19:
https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp
https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/PrintConfig.cpp
https://github.com/bambulab/BambuStudio/tree/master/resources/profiles/BBL

These are unsliced project 3MFs, not printer G-code. Use installed stock A1
printer/filament profiles in Bambu Studio; no machine startup code is invented.
"""
from __future__ import annotations

import io
import json
import math
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(Path(__file__).parent/'_vendor'))
import trimesh

CORE='http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
REL='http://schemas.openxmlformats.org/package/2006/relationships'
CT='http://schemas.openxmlformats.org/package/2006/content-types'
ET.register_namespace('',CORE)
BED=256.
MARGIN=16.
GAP=18. # Allows a 4 mm brim and room for tree supports between bounding boxes.
PRINTER='Bambu Lab A1 0.4 nozzle'
STOCK_PROCESS='0.20mm Standard @BBL A1'
FILAMENT='Generic PLA @BBL A1'
PROCESS_NAME='C3 Robot 0.20mm A1 PLA'

PROCESS={
    'layer_height':'0.2','initial_layer_print_height':'0.2',
    'wall_loops':'4','wall_generator':'arachne',
    'sparse_infill_density':'20%','sparse_infill_pattern':'gyroid',
    'top_shell_layers':'5','bottom_shell_layers':'5',
    'top_shell_thickness':'1.0','bottom_shell_thickness':'1.0',
    'enable_support':'1','support_type':'tree(auto)','support_style':'default',
    'support_threshold_angle':'35','support_on_build_plate_only':'0',
    'support_critical_regions_only':'0','support_remove_small_overhang':'1',
    'support_top_z_distance':'0.2','support_bottom_z_distance':'0.2',
    'support_interface_top_layers':'3','support_object_xy_distance':'0.35',
    'support_filament':'0','support_interface_filament':'0',
    'brim_type':'outer_only','brim_width':'4','brim_object_gap':'0.1',
    'enable_prime_tower':'0','print_sequence':'by layer',
    'outer_wall_speed':['60'],'inner_wall_speed':['100'],
    'top_surface_speed':['60'],'sparse_infill_speed':['120'],
    'initial_layer_speed':['30'],'initial_layer_infill_speed':['50'],
    'elefant_foot_compensation':'0.075'
}

# Post-rotations relative to the existing plate-oriented STL, not assembly CAD.
# Broad rear face on bed for retainer; ring lip on bed for cradle; rounded
# external faces downward and pegs upward for the pads and hand tips.
POST_ROTATIONS={
    'board_cradle':(180,0,0),'board_retainer':(180,0,0),
    'foot_pad_left':(180,0,0),'foot_pad_right':(180,0,0),
    'hand_waving':(180,0,0),'hand_resting':(180,0,0),
    'scarf':(90,0,0)
}
NO_SUPPORT={'board_retainer','screen_bezel','fit_frame','usb_plug_gauge',
            'insert_coupon_2.8_to_3.2','bezel_opening_35.93',
            'bezel_opening_36.23','bezel_opening_36.53'}


def xml_bytes(root):
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)


def sub(parent,tag,attrs=None,**kw):
    return ET.SubElement(parent,f'{{{CORE}}}{tag}',attrs or kw)


def load_mesh(path):
    mesh=trimesh.load_mesh(path,process=True)
    angles=POST_ROTATIONS.get(path.stem,(0,0,0))
    for angle,axis in zip(angles,np.eye(3)):
        if angle:mesh.apply_transform(trimesh.transformations.rotation_matrix(math.radians(angle),axis))
    mesh.apply_translation(-mesh.bounds[0])
    assert mesh.is_watertight and mesh.is_winding_consistent and mesh.volume>0,path
    return mesh,angles


def arrange(paths):
    entries=[]
    for path in paths:
        mesh,rotation=load_mesh(path)
        entries.append({'name':path.stem,'mesh':mesh,'source':str(path.relative_to(ROOT)),
                        'post_rotation_deg':list(rotation)})
    entries.sort(key=lambda e:(-e['mesh'].extents[1],-e['mesh'].extents[0]))
    # Deterministic shelves; search shelf widths to keep the cluster compact.
    best=None
    for width in np.arange(100,BED-2*MARGIN+.1,2):
        x=y=row_h=used_x=0.;positions=[];ok=True
        for e in entries:
            w,h=e['mesh'].extents[:2]
            if w>width:ok=False;break
            if x and x+w>width:
                y+=row_h+GAP;x=row_h=0.
            positions.append((x,y));used_x=max(used_x,x+w)
            x+=w+GAP;row_h=max(row_h,h)
        height=y+row_h
        if not ok or height>BED-2*MARGIN:continue
        score=used_x*height+.15*max(used_x,height)**2
        if best is None or score<best[0]:best=(score,positions,used_x,height)
    if best is None:raise ValueError('Parts do not fit on a single A1 plate')
    _,positions,width,height=best
    origin=np.array([(BED-width)/2,(BED-height)/2])
    for e,pos in zip(entries,positions):
        e['translation']=[float(pos[0]+origin[0]),float(pos[1]+origin[1]),0.]
        e['support']=e['name'] not in NO_SUPPORT
    return entries


def preview(entries,color,title):
    im=Image.new('RGB',(1024,1100),'#F8FAFB');d=ImageDraw.Draw(im)
    font='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    big=ImageFont.truetype(font,25);small=ImageFont.truetype(font,14)
    d.text((45,14),title,font=big,fill='#26343D')
    scale=3.5;x0=64;y0=1032
    d.rounded_rectangle((x0,y0-BED*scale,x0+BED*scale,y0),radius=12,fill='#E6EBEE',outline='#BAC8CF',width=2)
    for n in range(0,257,32):
        d.line((x0+n*scale,y0-BED*scale,x0+n*scale,y0),fill='#CFD8DD')
        d.line((x0,y0-n*scale,x0+BED*scale,y0-n*scale),fill='#CFD8DD')
    for e in entries:
        v=e['mesh'].vertices+e['translation']
        # Project all triangles, rather than draw misleading bounding-box parts.
        for face in e['mesh'].faces:
            pts=[(x0+v[i,0]*scale,y0-v[i,1]*scale) for i in face]
            d.polygon(pts,fill=color)
        lo=e['mesh'].bounds[0]+e['translation'];hi=e['mesh'].bounds[1]+e['translation']
        name=e['name'].replace('_',' ')
        box=d.textbbox((0,0),name,font=small)
        cx=x0+(lo[0]+hi[0])/2*scale
        d.text((cx-(box[2]-box[0])/2,y0-lo[1]*scale+5),name,font=small,fill='#26343D')
    d.text((64,1060),'A1 256 × 256 mm · PLA · 0.4 mm nozzle · 0.20 mm layers',font=small,fill='#52646E')
    return im


def write_project(path,entries,color,title):
    model=ET.Element(f'{{{CORE}}}model',{'unit':'millimeter','{http://www.w3.org/XML/1998/namespace}lang':'en-US',
                                      'xmlns:BambuStudio':'http://schemas.bambulab.com/package/2021'})
    for name,value in [('BambuStudio:3mfVersion','1'),('Application','C3 Robot Project Packager'),
                       ('Title',title),('Description','Unsliced A1 PLA project; print the fit-test plate first.')]:
        e=sub(model,'metadata',name=name);e.text=value
    resources=sub(model,'resources')
    materials=sub(resources,'basematerials',id='1')
    sub(materials,'base',name='PLA '+title,displaycolor=color+'FF')
    build=sub(model,'build')
    config=ET.Element('config')
    for index,e in enumerate(entries):
        mid=2+2*index;oid=mid+1;e['mesh_id']=mid;e['object_id']=oid
        mesh=e['mesh']
        obj=sub(resources,'object',id=str(mid),type='model',name=e['name']+'_mesh',pid='1',pindex='0')
        node=sub(obj,'mesh');vertices=sub(node,'vertices');triangles=sub(node,'triangles')
        for x,y,z in mesh.vertices:
            sub(vertices,'vertex',x=f'{x:.9g}',y=f'{y:.9g}',z=f'{z:.9g}')
        for a,b,c in mesh.faces:
            sub(triangles,'triangle',v1=str(a),v2=str(b),v3=str(c))
        wrapper=sub(resources,'object',id=str(oid),type='model',name=e['name'])
        components=sub(wrapper,'components');sub(components,'component',objectid=str(mid))
        transform='1 0 0 0 1 0 0 0 1 '+' '.join(f'{v:.9g}' for v in e['translation'])
        sub(build,'item',objectid=str(oid),transform=transform,printable='1')
        conf=ET.SubElement(config,'object',id=str(oid))
        for key,value in [('name',e['name']),('extruder','1'),('enable_support','1' if e['support'] else '0')]:
            ET.SubElement(conf,'metadata',key=key,value=value)
        part=ET.SubElement(conf,'part',id=str(mid),subtype='normal_part')
        for key,value in [('name',e['name']),('extruder','1'),('matrix','1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1'),
                          ('source_file',Path(e['source']).name),('source_object_id','0'),('source_volume_id','0')]:
            ET.SubElement(part,'metadata',key=key,value=value)
        ET.SubElement(part,'mesh_stat',face_count=str(len(mesh.faces)),edges_fixed='0',degenerate_facets='0',
                      facets_removed='0',facets_reversed='0',backwards_edges='0')
    plate=ET.SubElement(config,'plate')
    for key,value in [('plater_id','1'),('plater_name',title),('locked','false'),('bed_type','Textured PEI Plate'),
                      ('thumbnail_file','Metadata/plate_1.png')]:
        ET.SubElement(plate,'metadata',key=key,value=value)
    for index,e in enumerate(entries):
        instance=ET.SubElement(plate,'model_instance')
        for key,value in [('object_id',str(e['object_id'])),('instance_id','0'),('identify_id',str(index+1))]:
            ET.SubElement(instance,'metadata',key=key,value=value)
    process={'name':PROCESS_NAME,'type':'process','from':'project','version':'2.0.0.0',
             'inherits':STOCK_PROCESS,'print_settings_id':PROCESS_NAME,
             'compatible_printers':[PRINTER],**PROCESS}
    project={'name':'project_settings','from':'project','version':'2.0.0.0',
             'printer_settings_id':PRINTER,'printer_model':'Bambu Lab A1','printer_variant':'0.4',
             'nozzle_diameter':['0.4'],'print_settings_id':PROCESS_NAME,
             'filament_settings_id':[FILAMENT],'filament_type':['PLA'],'filament_vendor':['Generic'],
             'filament_colour':[color],'extruder_colour':[color],'filament_diameter':['1.75'],
             'filament_flow_ratio':['0.98'],'filament_max_volumetric_speed':['12'],
             'nozzle_temperature':['220'],'nozzle_temperature_initial_layer':['220'],
             'textured_plate_temp':['65'],'textured_plate_temp_initial_layer':['65'],
             'curr_bed_type':'Textured PEI Plate','printable_area':['0x0','256x0','256x256','0x256'],
             'printable_height':'256','bed_exclude_area':[],**PROCESS}
    content=ET.Element('Types',xmlns=CT)
    for ext,ctype in [('rels','application/vnd.openxmlformats-package.relationships+xml'),
                      ('model','application/vnd.ms-package.3dmanufacturing-3dmodel+xml'),
                      ('config','application/octet-stream'),('json','application/json'),('png','image/png')]:
        ET.SubElement(content,'Default',Extension=ext,ContentType=ctype)
    relationships=ET.Element('Relationships',xmlns=REL)
    ET.SubElement(relationships,'Relationship',Id='rel0',Target='/3D/3dmodel.model',
                  Type='http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel')
    ET.SubElement(relationships,'Relationship',Id='rel1',Target='/Metadata/plate_1.png',
                  Type='http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail')
    thumbnail=preview(entries,color,title)
    small=thumbnail.copy();small.thumbnail((512,512));bio=io.BytesIO();small.save(bio,format='PNG')
    record={'title':title,'printer':PRINTER,'filament':FILAMENT,'color':color,'bed_mm':[256,256],
            'edge_margin_mm':MARGIN,'minimum_bbox_gap_mm':GAP,
            'native_bambu_open_verified':False,'sliced':False,'gcode_included':False,
            'objects':[dict(name=e['name'],source=e['source'],object_id=e['object_id'],
                            translation_mm=e['translation'],post_rotation_deg=e['post_rotation_deg'],
                            automatic_support=e['support'],bounds_mm=(e['mesh'].bounds+e['translation']).tolist(),
                            volume_mm3=float(e['mesh'].volume)) for e in entries]}
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        z.writestr('[Content_Types].xml',xml_bytes(content))
        z.writestr('_rels/.rels',xml_bytes(relationships))
        z.writestr('3D/3dmodel.model',xml_bytes(model))
        z.writestr('Metadata/model_settings.config',xml_bytes(config))
        z.writestr('Metadata/project_settings.config',json.dumps(project,indent=2))
        z.writestr('Metadata/process_settings_1.config',json.dumps(process,indent=2))
        z.writestr('Metadata/plate_1.png',bio.getvalue())
        z.writestr('Metadata/c3_print_plan.json',json.dumps(record,indent=2))
    thumbnail.save(path.with_suffix('.png'))
    return record


def validate(path,expected):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        root=ET.fromstring(z.read('3D/3dmodel.model'))
        assert root.attrib['unit']=='millimeter'
        config=ET.fromstring(z.read('Metadata/model_settings.config'))
        project=json.loads(z.read('Metadata/project_settings.config'))
        objects={int(o.attrib['id']):o for o in root.findall(f'{{{CORE}}}resources/{{{CORE}}}object')}
        rows=[]
        for item in root.findall(f'{{{CORE}}}build/{{{CORE}}}item'):
            oid=int(item.attrib['objectid']);obj=objects[oid]
            mid=int(obj.find(f'{{{CORE}}}components/{{{CORE}}}component').attrib['objectid'])
            node=objects[mid].find(f'{{{CORE}}}mesh')
            vertices=np.array([[float(v.attrib[k]) for k in ('x','y','z')] for v in node.find(f'{{{CORE}}}vertices')])
            faces=np.array([[int(v.attrib[k]) for k in ('v1','v2','v3')] for v in node.find(f'{{{CORE}}}triangles')])
            assert faces.min()>=0 and faces.max()<len(vertices)
            mesh=trimesh.Trimesh(vertices,faces,process=True)
            assert mesh.is_watertight and mesh.is_winding_consistent and mesh.volume>0
            assert len(mesh.split(only_watertight=False))==1
            t=np.array([float(x) for x in item.attrib['transform'].split()])
            assert np.allclose(t[:9],[1,0,0,0,1,0,0,0,1])
            bounds=mesh.bounds+t[9:]
            assert np.all(bounds[0,:2]>=MARGIN-1e-5) and np.all(bounds[1,:2]<=BED-MARGIN+1e-5)
            assert abs(bounds[0,2])<1e-5 and bounds[1,2]<256
            original=next(e for e in expected['objects'] if e['object_id']==oid)
            assert abs(mesh.volume-original['volume_mm3'])<.01
            conf=config.find(f"object[@id='{oid}']")
            assert conf is not None and conf.find("metadata[@key='extruder']").attrib['value']=='1'
            assert int(conf.find('part').attrib['id'])==mid
            rows.append({'name':obj.attrib['name'],'bounds':bounds.tolist(),'closed':True})
        assert len(rows)==len(expected['objects'])
        for i,a in enumerate(rows):
            a=np.array(a['bounds'])
            for b in rows[i+1:]:
                b=np.array(b['bounds']);sep=np.maximum(a[0,:2]-b[1,:2],b[0,:2]-a[1,:2])
                assert max(sep)>=GAP-1e-4, 'Insufficient space for brim/support clearance'
        assert project['printer_settings_id']==PRINTER and project['nozzle_diameter']==['0.4']
        assert project['layer_height']=='0.2' and project['enable_support']=='1'
        assert not any(name.endswith('.gcode') for name in z.namelist())
        return {'file':path.name,'pass':True,'objects':rows,'settings_present':True,
                'native_bambu_open_verified':False,'sliced':False}


def main():
    if not json.loads((ROOT/'output/validation.json').read_text())['pass']:
        raise SystemExit('The source robot validation must pass before 3MF export')
    manifest=json.loads((ROOT/'output/manifest.json').read_text())
    folder=ROOT/'output/bambu_3mf';folder.mkdir(exist_ok=True)
    plates=[('01_FIT_TESTS_A1_04_PLA','Fit tests - print first','#F1ECE7',
             list((ROOT/'output/fit_tests').glob('*.stl')))]
    for index,color in enumerate(('white','teal','charcoal'),2):
        paths=[ROOT/'output/stl'/f"{p['name']}.stl" for p in manifest['parts'] if p['color']==color]
        plates.append((f'{index:02d}_{color.upper()}_A1_04_PLA',color.title()+' robot parts',
                       manifest['parameters']['colors'][color],paths))
    checks=[];records=[]
    for filename,title,color,paths in plates:
        entries=arrange(paths);path=folder/(filename+'.3mf')
        record=write_project(path,entries,color,title);records.append(record)
        checks.append(validate(path,record))
        print(f'{filename}: {len(entries)} objects, {path.stat().st_size/1024:.0f} KiB; package checks passed',flush=True)
    result={'pass':True,'printer':PRINTER,'layer_height_mm':.2,'filament':FILAMENT,
            'plate_count':len(checks),'plates':checks,'native_bambu_open_verified':False,'sliced':False,
            'source_urls':['https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp',
                           'https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/PrintConfig.cpp']}
    (folder/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
    (folder/'print-plan.json').write_text(json.dumps(records,indent=2)+'\n')
    (folder/'README.txt').write_text((ROOT/'cad/bambu_printing.txt').read_text())
    # Archive contents are complete single-plate projects; no AMS is necessary.
    target=ROOT/'deliverables/C3-Robot-Bambu-A1-3MF.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(folder.iterdir()):
            if p.is_file():z.write(p,p.name)
    print('Wrote',target)


if __name__=='__main__':
    main()
