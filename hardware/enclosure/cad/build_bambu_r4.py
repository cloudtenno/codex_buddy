#!/usr/bin/env python3
"""Three full-body PETG plates; frozen core writer supplies standard 3MF mesh XML.

Profile inheritance and embedded-filament naming verified 2026-11-22:
https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp
https://github.com/bambulab/BambuStudio/blob/master/resources/profiles/BBL/filament/Generic%20PETG%20%40BBL%20A1.json
https://github.com/bambulab/BambuStudio/blob/master/resources/profiles/BBL/filament/Generic%20PETG%20%40base.json
https://github.com/bambulab/BambuStudio/blob/master/resources/profiles/BBL/filament/fdm_filament_pet.json
No machine or filament startup/shutdown G-code is invented or copied.
"""
import io
import json
import shutil
import subprocess
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from PIL import ImageDraw,ImageFont

import build_bambu_3mf as b
from geometry import Geometry

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/revision-4'
FILAMENT='C3 Robot R4 Generic PETG @BBL A1'
STOCK_FILAMENT='Generic PETG @BBL A1'
PETG={
    'filament_type':['PETG'],'filament_vendor':['Generic'],
    'filament_diameter':['1.75'],'filament_density':['1.27'],
    'filament_flow_ratio':['0.95'],'filament_max_volumetric_speed':['8'],
    'nozzle_temperature':['255'],'nozzle_temperature_initial_layer':['255'],
    'nozzle_temperature_range_low':['220'],'nozzle_temperature_range_high':['270'],
    'textured_plate_temp':['80'],'textured_plate_temp_initial_layer':['80'],
    'hot_plate_temp':['80'],'hot_plate_temp_initial_layer':['80'],
    'fan_min_speed':['40'],'fan_max_speed':['90'],'fan_cooling_layer_time':['30'],
    'close_fan_the_first_x_layers':['3'],'slow_down_layer_time':['12'],
    'slow_down_min_speed':['20'],'overhang_fan_speed':['90'],
    'overhang_fan_threshold':['10%'],'slow_down_for_layer_cooling':['1'],
    'reduce_fan_stop_start_freq':['1'],'filament_shrink':['100%']}
PROCESS_OVERRIDES={'wall_loops':'6','support_top_z_distance':'0.3',
                   'support_object_xy_distance':'0.4'}


def petg_preview(entries,color,title):
    im=b.preview(entries,color,title)
    d=ImageDraw.Draw(im)
    d.rectangle((0,1045,1024,1100),fill='#F8FAFB')
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',14)
    d.text((64,1060),'A1 256 × 256 mm · PETG · 0.4 mm nozzle · 0.20 mm layers',font=font,fill='#52646E')
    return im


def write_petg_project(path,entries,color,title):
    b.PROCESS_NAME='C3 Robot R4 0.20mm A1 PETG'
    b.FILAMENT=FILAMENT
    b.PROCESS.update(PROCESS_OVERRIDES)
    record=b.write_project(path,entries,color,title)
    with zipfile.ZipFile(path) as z:payload={n:z.read(n) for n in z.namelist()}
    core=ET.fromstring(payload['3D/3dmodel.model'])
    for n in core.findall(f'{{{b.CORE}}}metadata'):
        if n.attrib['name']=='Description':n.text='Complete robot color plate. Unsliced Bambu A1 PETG project.'
        if n.attrib['name']=='Application':n.text='C3 Robot R4 PETG Packager'
    for n in core.findall(f'{{{b.CORE}}}resources/{{{b.CORE}}}basematerials/{{{b.CORE}}}base'):
        n.attrib['name']='PETG '+title
    payload['3D/3dmodel.model']=b.xml_bytes(core)
    project=json.loads(payload['Metadata/project_settings.config'])
    project.update(PETG)
    project.update(filament_settings_id=[FILAMENT],filament_colour=[color],extruder_colour=[color])
    payload['Metadata/project_settings.config']=json.dumps(project,indent=2).encode()
    filament={'name':FILAMENT,'type':'filament','from':'project','version':'2.0.0.0',
              'inherits':STOCK_FILAMENT,'filament_settings_id':[FILAMENT],
              'filament_id':'GFG99','compatible_printers':[b.PRINTER],
              'filament_colour':[color],**PETG}
    payload['Metadata/filament_settings_1.config']=json.dumps(filament,indent=2).encode()
    record.update(material='PETG',filament=FILAMENT,stock_filament=STOCK_FILAMENT,
                  release_scope='Complete robot, single-color plate',insert_pilot_mm=4.3,
                  usb_screen_view_side='left',wall_loops=6,nozzle_temperature_c=255,
                  bed_temperature_c=80,maximum_volumetric_flow_mm3_s=8,
                  support_top_z_distance_mm=.3,support_object_xy_distance_mm=.4)
    payload['Metadata/c3_print_plan.json']=json.dumps(record,indent=2).encode()
    thumbnail=petg_preview(entries,color,title)
    small=thumbnail.copy();small.thumbnail((512,512));buffer=io.BytesIO();small.save(buffer,format='PNG')
    payload['Metadata/plate_1.png']=buffer.getvalue()
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,data in payload.items():z.writestr(name,data)
    thumbnail.save(path.with_suffix('.png'))
    return record


def stored_mesh(z,object_id):
    import trimesh
    root=ET.fromstring(z.read('3D/3dmodel.model'))
    objects={int(o.attrib['id']):o for o in root.findall(f'{{{b.CORE}}}resources/{{{b.CORE}}}object')}
    mid=int(objects[object_id].find(f'{{{b.CORE}}}components/{{{b.CORE}}}component').attrib['objectid'])
    node=objects[mid].find(f'{{{b.CORE}}}mesh')
    vertices=np.array([[float(v.attrib[k]) for k in ('x','y','z')] for v in node.find(f'{{{b.CORE}}}vertices')])
    faces=np.array([[int(v.attrib[k]) for k in ('v1','v2','v3')] for v in node.find(f'{{{b.CORE}}}triangles')])
    return trimesh.Trimesh(vertices,faces,process=True)


def validate_left_opening(path,record):
    """Test the actual full-body shell from the WHITE 3MF in screen coordinates."""
    import trimesh
    with zipfile.ZipFile(path) as z:
        e=next(e for e in record['objects'] if e['name']=='front_shell')
        mesh=stored_mesh(z,e['object_id'])
        original=trimesh.load_mesh(OUT/'assembly_stl/front_shell.stl',process=True)
        pose=trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0])
        rotated=original.copy();rotated.apply_transform(pose)
        mesh.apply_translation(rotated.bounds[0]);mesh.apply_transform(np.linalg.inv(pose))
        g=Geometry();solid=g.lib.Manifold(g.lib.Mesh64(mesh.vertices,np.asarray(mesh.faces,dtype=np.uint64)))
        assert str(solid.status())=='Error.NoError'
        values={}
        for side,x in [('screen_left',-9.8),('screen_right',9.8)]:
            values[side]=max(0,g.volume(g.intersect(solid,g.box((x,-9,37.8),(.3,.3,.3)))))
        assert values['screen_left']<1e-5 and values['screen_right']>.02,values
    return {'pass':True,'view':'Screen facing you, USB down','side':'left',
            'socket_center_x_mm':-2.825,'full_body_probe_intersections_mm3':values}


def validate_petg(path,record):
    checks=b.validate(path,record)
    with zipfile.ZipFile(path) as z:
        project=json.loads(z.read('Metadata/project_settings.config'))
        filament=json.loads(z.read('Metadata/filament_settings_1.config'))
        process=json.loads(z.read('Metadata/process_settings_1.config'))
        for key,value in PETG.items():
            assert project[key]==value,(key,project[key])
            assert filament[key]==value,(key,filament[key])
        assert filament['inherits']==STOCK_FILAMENT
        assert project['filament_settings_id']==[filament['name']]
        for key,value in PROCESS_OVERRIDES.items():
            assert project[key]==value and process[key]==value,key
        config=ET.fromstring(z.read('Metadata/model_settings.config'))
        for obj in config.findall('object'):
            name=obj.find("metadata[@key='name']").attrib['value']
            supported=obj.find("metadata[@key='enable_support']").attrib['value']=='1'
            assert supported==(name not in ('board_retainer','screen_bezel')),name
        root=ET.fromstring(z.read('3D/3dmodel.model'))
        for item in root.findall(f'{{{b.CORE}}}build/{{{b.CORE}}}item'):
            t=np.array(list(map(float,item.attrib['transform'].split())))
            assert np.linalg.det(t[:9].reshape(3,3))>0
    checks['petg_profile_verified']=True
    return checks


def main():
    assert json.loads((OUT/'validation.json').read_text())['pass']
    manifest=json.loads((OUT/'manifest.json').read_text())
    # R4 standalone meshes already have every final print rotation applied.
    for row in manifest['parts']:b.POST_ROTATIONS[row['name']]=(0,0,0)
    folder=OUT/'bambu_3mf';folder.mkdir(exist_ok=True)
    records=[];checks=[];all_names=[]
    for color in ('white','teal','charcoal'):
        paths=[OUT/'stl'/f"{r['name']}.stl" for r in manifest['parts'] if r['color']==color]
        entries=b.arrange(paths)
        for e in entries:e['support']=e['name'] not in ('board_retainer','screen_bezel')
        path=folder/f'C3-Robot-R4-{color.title()}-A1-PETG.3mf'
        record=write_petg_project(path,entries,manifest['parameters']['colors'][color],f'C3 Robot R4 - {color.title()} PETG')
        check=validate_petg(path,record)
        if color=='white':check['handedness']=validate_left_opening(path,record)
        checker=Path('/tmp/esp-c3-check-3mf')
        if checker.exists():
            imported=json.loads(subprocess.check_output([str(checker),str(path)],text=True))
            assert imported['instances']==len(entries)
            assert imported['faces']==sum(len(e['mesh'].faces) for e in entries)
            check['independent_assimp_import']=imported
        records.append(record);checks.append(check);all_names.extend(e['name'] for e in entries)
        for f in (path,path.with_suffix('.png')):shutil.copy2(f,ROOT/'deliverables'/f.name)
        print(f'{color}: {len(entries)} parts, PETG settings and mesh checks passed',flush=True)
    assert Counter(all_names)==Counter(r['name'] for r in manifest['parts'])
    assert len(all_names)==15
    (folder/'print-plan.json').write_text(json.dumps(records,indent=2)+'\n')
    (folder/'validation.json').write_text(json.dumps({'pass':True,'plate_count':3,'part_count':15,
        'material':'PETG','plates':checks,'native_bambu_open_verified':False,'sliced':False},indent=2)+'\n')


if __name__=='__main__':main()
