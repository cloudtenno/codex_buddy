#!/usr/bin/env python3
"""Geometry, fit-proxy, STL round-trip and STEP topology checks.

STEP checks reconstruct the stored FACETED_BREP shells without using the
writer. They are not a substitute for a native FreeCAD/CadQuery import test.
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull

from build_robot_r4 import Model, ROOT
from retainer_printability_r3 import screen as screen_retainer
import trimesh


def step_solids(path):
    text=path.read_text()
    assert "SI_UNIT(.MILLI.,.METRE.)" in text,'Missing millimetre unit'
    data=text.split('DATA;\n',1)[1].split('ENDSEC;',1)[0]
    entities={int(i):v for i,v in re.findall(r'#(\d+)=(.*?);',data,re.S)}
    for entity in entities.values():
        assert all(int(i) in entities for i in re.findall(r'#(\d+)',entity)), 'Dangling STEP reference'
    refs=lambda entity:[int(i) for i in re.findall(r'#(\d+)',entity)]
    result={}
    for value in entities.values():
        if not value.startswith('FACETED_BREP('):continue
        name=re.match(r"FACETED_BREP\('([^']+)'",value)[1]
        shell=entities[refs(value)[0]]
        assert shell.startswith('CLOSED_SHELL(')
        vertices=[];faces=[];index={}
        for face_id in refs(shell):
            face=entities[face_id];assert face.startswith('FACE_SURFACE(')
            assert entities[refs(face)[1]].startswith('PLANE('), 'Faceted representation requires planar faces'
            bound=entities[refs(face)[0]];assert '.T.' in bound
            loop=entities[refs(bound)[0]];assert loop.startswith('POLY_LOOP(')
            triangle=[]
            for point_id in refs(loop):
                if point_id not in index:
                    point=entities[point_id]
                    nums=point.split('(',2)[2].rstrip(')')
                    vertices.append([float(x) for x in nums.split(',')]);index[point_id]=len(vertices)-1
                triangle.append(index[point_id])
            assert len(triangle)==3
            faces.append(triangle)
        mesh=trimesh.Trimesh(vertices,faces,process=True)
        assert mesh.is_watertight and mesh.is_winding_consistent and mesh.volume>0,name
        assert len(mesh.split(only_watertight=False))==1,name
        result[name]=mesh
    assert result,'No STEP solids'
    return result


def validate(output):
    manifest=json.loads((output/'manifest.json').read_text())
    p=manifest['parameters'];model=Model(p,manifest['backend']).build();g=model.g
    report={'backend':g.backend,'printable_parts':{},'fit_tests':{},'clashes':[],
            'fit_proxy_intersections':{},'step_topology_roundtrip':{},
            'native_cad_step_import_verified':False,'physical_fit_verified':False,
            'intersection_failure_threshold_mm3':.01}
    faults=[];meshes={}
    for part in manifest['parts']:
        name=part['name'];s=model.parts[name][0]
        mesh=trimesh.load_mesh(output/'assembly_stl'/f'{name}.stl',process=True)
        plate=trimesh.load_mesh(output/'stl'/f'{name}.stl',process=True)
        good=(mesh.is_watertight and mesh.is_winding_consistent and
              plate.is_watertight and plate.is_winding_consistent and
              len(mesh.split(only_watertight=False))==1 and len(plate.split(only_watertight=False))==1 and
              mesh.volume>0 and np.allclose(mesh.volume,plate.volume,atol=.1,rtol=1e-5) and abs(plate.bounds[0,2])<1e-5)
        report['printable_parts'][name]={'pass':bool(good),'closed':bool(mesh.is_watertight),
                                        'volume_mm3':float(mesh.volume),'triangles':len(mesh.faces),
                                        'plate_dimensions_mm':plate.extents.tolist()}
        if not good:faults.append(f'Invalid STL {name}')
        meshes[name]=mesh
        step=step_solids(output/'step'/f'{name}.step')[name]
        delta=float(np.max(abs(step.bounds-mesh.bounds)))
        step_ok=bool(delta<1e-4 and abs(step.volume-mesh.volume)<.1)
        report['step_topology_roundtrip'][name]={'pass':step_ok,'bounds_error_mm':delta,
                                               'volume_error_mm3':abs(step.volume-mesh.volume)}
        if not step_ok:faults.append(f'STEP mismatch {name}')
    for path in sorted((output/'fit_tests').glob('*.stl')):
        mesh=trimesh.load_mesh(path,process=True)
        good=mesh.is_watertight and mesh.is_winding_consistent and len(mesh.split(only_watertight=False))==1 and mesh.volume>0
        report['fit_tests'][path.stem]={'pass':bool(good),'closed':bool(mesh.is_watertight)}
        if not good:faults.append(f'Invalid coupon {path.name}')
    names=list(model.parts)
    pairs=0
    for i,a in enumerate(names):
        sa=model.parts[a][0];ba=np.array(sa.bounding_box()).reshape(2,3)
        for b in names[i+1:]:
            sb=model.parts[b][0];bb=np.array(sb.bounding_box()).reshape(2,3)
            if np.all(np.minimum(ba[1],bb[1])-np.maximum(ba[0],bb[0])>0):
                pairs+=1;volume=max(0,g.volume(g.intersect(sa,sb)))
                if volume>.01:report['clashes'].append({'parts':[a,b],'volume_mm3':volume})
    report['overlapping_bounding_box_pairs_checked']=pairs
    if report['clashes']:faults.append('Assembly interference')
    central=g.cylinder((0,p['display_front_y']+p['measured_stack_depth'],model.z),
                       (0,p['display_front_y']+p['max_populated_depth']+p['rear_component_clearance'],model.z),17.5)
    board=model.references['board_envelope_REFERENCE_ONLY'][0]
    for name,(shape,color) in model.parts.items():
        values={}
        for label,proxy in [('board_envelope',board),('central_component_keepout',central),
                            ('usb_plug_clearance',model.plug_clearance),('usb_cable_route',model.cable_path)]:
            volume=max(0,g.volume(g.intersect(shape,proxy)))
            values[label]=volume
            if volume>.01:faults.append(f'{name} intersects {label}: {volume:.4f} mm3')
        report['fit_proxy_intersections'][name]=values
    # Check the rear insertion trajectory with the retainer and cover removed.
    # Static non-overlap alone cannot establish that an assembly can be built.
    insertion=g.union(board,central,model.plug_clearance)
    obstacles=g.union(*[shape for name,(shape,color) in model.parts.items()
                        if name not in ('rear_cover','board_retainer')])
    report['rear_insertion_proxy_sweep']=[]
    for dy in (0,2,5,10,20,40):
        volume=max(0,g.volume(g.intersect(obstacles,g.move(insertion,(0,dy,0)))))
        report['rear_insertion_proxy_sweep'].append({'rear_offset_mm':dy,'overlap_mm3':volume})
        if volume>.01:faults.append(f'Rear insertion blocked at Y offset {dy}: {volume:.4f} mm3')
    # Exact linear sweep of the cylindrical/box proxy primitives along Y.
    # This covers all intermediate positions, not just the six samples above.
    distance=40
    cy=model.socket_y
    cx=model.socket_x
    c=2*p['usb_clearance_per_side']
    stack=p['measured_stack_depth']
    socket_depth=p['usb_socket_rear_depth']-stack
    swept=g.union(
        model.ycyl(0,model.z,p['display_front_y'],p['display_front_y']+stack+distance,p['circular_assembly_diameter']/2),
        g.box((0,p['display_front_y']+stack/2+distance/2,model.port_z+3),
              (p['usb_flare_width'],stack+distance,6)),
        g.box((cx,cy+distance/2,model.port_z+1.5),
              (p['usb_socket_width'],socket_depth+distance,3)),
        model.ycyl(0,model.z,p['display_front_y']+stack,p['display_front_y']+p['max_populated_depth']+p['rear_component_clearance']+distance,17.5),
        g.box((cx,cy+distance/2,model.port_z-p['usb_plug_length']/2),
              (p['usb_plug_width']+c,p['usb_plug_depth']+c+distance,p['usb_plug_length']+1)))
    volume=max(0,g.volume(g.intersect(obstacles,swept)))
    report['continuous_rear_insertion_sweep']={'travel_mm':distance,'overlap_mm3':volume,'pass':volume<.01}
    if volume>.01:faults.append(f'Continuous rear insertion sweep blocked: {volume:.4f} mm3')
    report['retainer_installation_samples']=[]
    obstacles=g.union(model.parts['front_shell'][0],model.parts['screen_bezel'][0],
                      board,central,model.plug_clearance,model.cable_path)
    maximum=0.;worst=0.
    for dy in np.arange(0,40.001,.25):
        volume=max(0,g.volume(g.intersect(obstacles,g.move(model.parts['board_retainer'][0],(0,float(dy),0)))))
        if volume>maximum:maximum=volume;worst=float(dy)
    good=maximum<.01
    report['retainer_installation_samples']={'travel_mm':40,'sample_interval_mm':.25,
        'sample_count':161,'max_overlap_mm3':maximum,'worst_offset_mm':worst,
        'pass':good,'continuous_sweep_verified':False,
        'obstacles':'Shell, bezel, installed board, component envelope, plug and cable'}
    if not good:faults.append(f'Retainer rear installation blocked: {maximum:.4f} mm3')
    # The lower hatch permits loading a terminated cable rather than
    # threading a connector through the small round cable exit.
    report['cable_loading_samples']=[]
    shell=model.parts['front_shell'][0]
    for dy in np.arange(0,40.001,.25):
        v=max(0,g.volume(g.intersect(shell,g.move(model.cable_path,(0,float(dy),0)))))
        if v>.01:faults.append(f'Cable loading blocked at {dy:.2f}: {v:.4f} mm3')
        report['cable_loading_samples'].append({'rear_offset_mm':float(dy),'overlap_mm3':v})
    lower=g.clip(model.parts['rear_cover'][0],2,upper=16.5)
    projected=g.rotate(lower,(90,0,0)).project()
    report['open_cover_cable_notch']={'pass':len(projected.to_polygons())==1 and projected.area()>20,
        'lower_projection_contours':len(projected.to_polygons()),
        'note':'Single open outline, not a closed cable hole requiring connector threading.'}
    if not report['open_cover_cable_notch']['pass']:faults.append('Lower cover cable opening is closed')
    report['retainer_printability']=screen_retainer(model)
    if not report['retainer_printability']['pass']:faults.append('Retainer layer-section screen failed')
    assembly=step_solids(output/'robot_assembly.step')
    if set(assembly)!=set(meshes):faults.append('STEP assembly part list mismatch')
    report['step_assembly_solid_count']=len(assembly)
    support=np.vstack([m.vertices[np.abs(m.vertices[:,2])<.002,:2] for m in meshes.values()])
    hull=ConvexHull(support)
    masses=np.array([m.volume for m in meshes.values()])
    cog=np.average(np.array([m.center_mass for m in meshes.values()]),axis=0,weights=masses)
    signed=hull.equations[:,:2]@cog[:2]+hull.equations[:,2]
    report['printed_geometry_stability']={'uniform_density_center_mm':cog.tolist(),
        'support_polygon_mm':support[hull.vertices].tolist(),
        'margin_mm':float(-signed.max()),'pass':bool(np.all(signed<0)),
        'note':'Printed geometry only; excludes electronics mass, cable pull and surface friction.'}
    if not np.all(signed<0):faults.append('Printed center of mass outside support polygon')
    bounds=np.array(manifest['assembly_bounds_mm'])
    report['assembly_dimensions_mm']=(bounds[1]-bounds[0]).tolist()
    if abs(report['assembly_dimensions_mm'][2]-100)>.01:faults.append('Overall height differs from 100 mm')
    if len(meshes)!=15 or 'board_cradle' in meshes:faults.append('R4 should have 15 parts with an integral front seat')
    if report['fit_tests']:faults.append('R4 full release should not contain test pieces')
    report['shared_fasteners']={
        'insert_count':len(model.shared_mounts),'thread':'M3','screw_length_mm':p['screw_length'],
        'insert_od_mm':p['insert_outer_diameter_reference'],'insert_length_mm':p['insert_length'],
        'pilot_mm':p['insert_pilot_diameter'],'pocket_depth_mm':p['insert_pocket_depth'],
        'solid_floor_mm':p['insert_floor'],'boss_od_mm':p['insert_boss_diameter'],
        'under_head_to_insert_entry_mm':p['screw_seat_y']-p['insert_entry_y'],
        'screw_tip_clearance_mm':p['insert_pocket_depth']-(p['screw_length']-(p['screw_seat_y']-p['insert_entry_y']))}
    report['usb_datum']={'view':'screen front, USB down; X right, Y rear',
        'socket_center_x_mm':cx,'socket_center_y_mm':cy,
        'total_rear_depth_from_screen_face_mm':p['usb_socket_rear_depth'],
        'flare_width_mm':p['usb_flare_width'],
        'cable_dimensions_provisional':p['provisional_cable_dimensions']}
    report['revision_1_contact_geometry_verified_by']='cad/test_revision4.py'
    report['faults']=faults;report['pass']=not faults
    (output/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'pass':report['pass'],'parts':len(meshes),'fit_tests':len(report['fit_tests']),
                      'clashes':report['clashes'],'faults':faults,
                      'dimensions_mm':report['assembly_dimensions_mm'],
                      'printed_geometry_balance_margin_mm':report['printed_geometry_stability']['margin_mm'],
                      'STEP_solids':len(assembly),'native_cad_import_verified':False},indent=2))
    if faults:raise SystemExit(1)


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,default=ROOT/'output'/'revision-4');args=ap.parse_args()
    validate(args.output)
