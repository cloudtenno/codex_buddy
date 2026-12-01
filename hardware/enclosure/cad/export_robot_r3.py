"""R3 solid exports with a four-piece fit subset and STL round-trip checks."""
import csv
import json
import numpy as np
from build_robot import print_mesh
from step_faceted import write_step
import trimesh

def export(model, output):
    g,p=model.g,model.p
    output.mkdir(parents=True,exist_ok=True)
    for sub in ['stl','step','assembly_stl','fit_tests','fixture_assembly_stl','previews']:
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
        for path in (output/'assembly_stl'/f'{name}.stl',output/'stl'/f'{name}.stl'):
            stored=trimesh.load_mesh(path,process=True)
            if not stored.is_watertight or len(stored.split(only_watertight=False))!=1:
                raise RuntimeError(f'Invalid STL round trip: {path}')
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
    for name,shape in model.fixture_assembly.items():
        path=output/'fixture_assembly_stl'/f'{name}.stl'
        g.mesh(shape).export(path)
        stored=trimesh.load_mesh(path,process=True)
        if not stored.is_watertight or len(stored.split(only_watertight=False))!=1:
            raise RuntimeError(f'Invalid fixture assembly STL: {name}')
    for name in ('board_retainer','screen_bezel'):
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

