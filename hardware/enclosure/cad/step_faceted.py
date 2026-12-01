"""Write genuine AP214 faceted solid B-reps, NOT analytic CAD surfaces.

Every manifold triangle becomes a planar FACE_SURFACE / POLY_LOOP in a
CLOSED_SHELL. FACE_SURFACE + PLANE satisfies representation rule WR3.
Primary entity definitions:
https://www.steptools.com/stds/stp_aim/html/t_faceted_brep.html
https://www.steptools.com/stds/stp_aim/html/t_poly_loop.html
"""
from datetime import datetime, timezone
from pathlib import Path
import numpy as np


def write_step(path, parts):
    lines = []
    def add(value):
        lines.append(f"#{len(lines)+1}={value};\n")
        return f"#{len(lines)}"
    app = add("APPLICATION_CONTEXT('automotive_design')")
    add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{app})")
    pc = add(f"PRODUCT_CONTEXT('',{app},'mechanical')")
    dc = add(f"PRODUCT_DEFINITION_CONTEXT('part definition',{app},'design')")
    mm = add("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
    rad = add("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
    sr = add("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
    tol = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-6),{mm},'distance_accuracy_value','')")
    ctx = add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({tol}))GLOBAL_UNIT_ASSIGNED_CONTEXT(({mm},{rad},{sr}))REPRESENTATION_CONTEXT('',''))")
    # A single product contains named colored solid items in assembly coordinates.
    product = add(f"PRODUCT('robot','Robot fit prototype','FACETED BREP export',({pc}))")
    formation = add(f"PRODUCT_DEFINITION_FORMATION('1','',{product})")
    definition = add(f"PRODUCT_DEFINITION('design','',{formation},{dc})")
    pds = add(f"PRODUCT_DEFINITION_SHAPE('','',{definition})")
    breps, styles = [], []
    for name, mesh, color in parts:
        if not mesh.is_watertight or not mesh.is_winding_consistent:
            raise ValueError(f"Cannot export nonclosed solid: {name}")
        points = [add("CARTESIAN_POINT('',(" + ",".join(f"{float(x):.12E}" for x in p) + "))") for p in mesh.vertices]
        faces = []
        for tri,normal in zip(mesh.faces,mesh.face_normals):
            loop = add("POLY_LOOP('',(" + ",".join(points[int(v)] for v in tri) + "))")
            bound = add(f"FACE_OUTER_BOUND('',{loop},.T.)")
            direction = mesh.vertices[tri[1]]-mesh.vertices[tri[0]]
            direction /= np.linalg.norm(direction)
            n = add("DIRECTION('',(" + ",".join(f"{float(v):.12E}" for v in normal) + "))")
            x = add("DIRECTION('',(" + ",".join(f"{float(v):.12E}" for v in direction) + "))")
            placement = add(f"AXIS2_PLACEMENT_3D('',{points[int(tri[0])]},{n},{x})")
            plane = add(f"PLANE('',{placement})")
            faces.append(add(f"FACE_SURFACE('',({bound}),{plane},.T.)"))
        shell = add(f"CLOSED_SHELL('{name}',(" + ",".join(faces) + "))")
        brep = add(f"FACETED_BREP('{name}',{shell})")
        breps.append(brep)
        rgb = tuple(int(color.lstrip('#')[i:i+2], 16)/255 for i in (0,2,4))
        c = add("COLOUR_RGB(''," + ",".join(f"{v:.6f}" for v in rgb) + ")")
        fill = add(f"FILL_AREA_STYLE_COLOUR('',{c})")
        area = add(f"FILL_AREA_STYLE('',({fill}))")
        surf = add(f"SURFACE_STYLE_FILL_AREA({area})")
        side = add(f"SURFACE_SIDE_STYLE('',({surf}))")
        usage = add(f"SURFACE_STYLE_USAGE(.BOTH.,{side})")
        assignment = add(f"PRESENTATION_STYLE_ASSIGNMENT(({usage}))")
        styles.append(add(f"STYLED_ITEM('{name}',({assignment}),{brep})"))
    rep = add("FACETED_BREP_SHAPE_REPRESENTATION('Robot fit prototype',(" + ",".join(breps) + f"),{ctx})")
    add(f"SHAPE_DEFINITION_REPRESENTATION({pds},{rep})")
    add("MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(" + ",".join(styles) + f"),{ctx})")
    header = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('Faceted solid prototype; analytic regeneration requires CadQuery'),'2;1');\n"
              f"FILE_NAME('{Path(path).name}','{datetime.now(timezone.utc).isoformat()}',(''),(''),'ESP-C3 robot generator','Manifold 3.5.4','');\n"
              "FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\nDATA;\n")
    Path(path).write_text(header + ''.join(lines) + "ENDSEC;\nEND-ISO-10303-21;\n")
