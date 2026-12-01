"""Small CSG interface shared by the offline and analytic CAD backends.

Official API references:
https://cadquery.readthedocs.io/en/latest/classreference.html#cadquery.Solid
https://cadquery.readthedocs.io/en/latest/classreference.html#cadquery.Shape.transformGeometry
Manifold's installed manifold3d.pyi is the version-specific binding reference:
https://github.com/elalish/manifold/tree/master/bindings/python
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

vendor = Path(__file__).parent / "_vendor"
if vendor.exists():
    sys.path.insert(0, str(vendor))


class Geometry:
    def __init__(self, backend="manifold", segments=128):
        self.backend = backend
        self.segments = segments
        if backend == "manifold":
            import manifold3d
            self.lib = manifold3d
        elif backend == "cadquery":
            import cadquery
            self.lib = cadquery
        else:
            raise ValueError(backend)

    def ellipsoid(self, center, radii):
        if self.backend == "manifold":
            return self.lib.Manifold.sphere(1, self.segments).scale(radii).translate(center)
        # Nonuniform scaling converts the sphere to an exact spline surface.
        cq = self.lib
        matrix = cq.Matrix([[radii[0], 0, 0, 0], [0, radii[1], 0, 0],
                            [0, 0, radii[2], 0], [0, 0, 0, 1]])
        return cq.Solid.makeSphere(1, angleDegrees1=-90, angleDegrees2=90).transformGeometry(matrix).translate(center)

    def box(self, center, size):
        if self.backend == "manifold":
            return self.lib.Manifold.cube(size, True).translate(center)
        return self.lib.Workplane("XY").box(*size).val().translate(center)

    def cylinder(self, start, end, radius, radius_end=None):
        a, b = np.asarray(start, float), np.asarray(end, float)
        d = b - a
        length = float(np.linalg.norm(d))
        if length <= 0:
            raise ValueError("Cylinder must have positive length")
        r2 = radius if radius_end is None else radius_end
        if self.backend == "cadquery":
            cq = self.lib
            if abs(radius-r2) < 1e-9:
                return cq.Solid.makeCylinder(radius, length, cq.Vector(*a), cq.Vector(*d))
            return cq.Solid.makeCone(radius, r2, length, cq.Vector(*a), cq.Vector(*d))
        z = d / length
        helper = np.array([1., 0, 0]) if abs(z[0]) < .9 else np.array([0., 1, 0])
        x = np.cross(helper, z); x /= np.linalg.norm(x)
        y = np.cross(z, x)
        mat = np.column_stack((x, y, z, a))
        return self.lib.Manifold.cylinder(length, radius, r2, self.segments).transform(mat)

    def capsule(self, start, end, radius):
        return self.union(self.cylinder(start, end, radius),
                          self.ellipsoid(start, (radius,)*3),
                          self.ellipsoid(end, (radius,)*3))

    def union(self, *shapes):
        if not shapes:
            raise ValueError("Empty union")
        s = shapes[0]
        for t in shapes[1:]:
            s = s + t if self.backend == "manifold" else s.fuse(t)
        return s

    def cut(self, s, *cutters):
        for t in cutters:
            s = s - t if self.backend == "manifold" else s.cut(t)
        return s

    def intersect(self, a, b):
        return a ^ b if self.backend == "manifold" else a.intersect(b)

    def clip(self, s, axis, lower=-200, upper=200):
        center, size = [0., 0., 0.], [500., 500., 500.]
        center[axis] = (lower + upper) / 2
        size[axis] = upper - lower
        return self.intersect(s, self.box(center, size))

    def move(self, s, offset):
        return s.translate(offset)

    def rotate(self, s, angles):
        if self.backend == "manifold":
            return s.rotate(angles)
        for axis, angle in zip([(1,0,0), (0,1,0), (0,0,1)], angles):
            if angle:
                s = s.rotate((0,0,0), axis, angle)
        return s

    def volume(self, s):
        return float(s.volume() if self.backend == "manifold" else s.Volume())

    def mesh(self, s):
        import trimesh
        if self.backend == "manifold":
            # Remove Boolean slivers smaller than 2 microns before writing
            # float32 STL; otherwise distinct vertices can quantize together.
            raw = s.simplify(.002).to_mesh64()
            vertices, faces = np.asarray(raw.vert_properties)[:, :3], np.asarray(raw.tri_verts)
        else:
            v, f = s.tessellate(.025, .08)
            vertices, faces = np.array([p.toTuple() for p in v]), np.array(f)
        return trimesh.Trimesh(vertices=vertices, faces=faces, process=True)


def radial(degrees, radius, z0):
    a = math.radians(degrees)
    return radius * math.cos(a), z0 + radius * math.sin(a)
