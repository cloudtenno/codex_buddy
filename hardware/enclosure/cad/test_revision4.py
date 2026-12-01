"""R4 release contracts: left USB, retained structure, and actual PETG metadata.

ROBOT_R4_BASELINE=3 checks the changed requirements against frozen R3.
"""
import importlib
import json
import os
from pathlib import Path
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
from geometry import Geometry
from build_robot import print_mesh

BASE=Path(__file__).parent


class Revision4ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline=os.environ.get('ROBOT_R4_BASELINE')=='3'
        r='3' if cls.baseline else '4'
        module=importlib.import_module('build_robot_r'+r)
        cls.model=module.Model(json.loads((BASE/f'parameters_r{r}.json').read_text())).build()
        cls.g=cls.model.g

    def test_full_body_usb_is_screen_view_left(self):
        shell=self.model.parts['front_shell'][0]
        left=self.g.box((-9.8,-9,37.8),(.3,.3,.3))
        right=self.g.box((9.8,-9,37.8),(.3,.3,.3))
        self.assertLess(abs(self.g.volume(self.g.intersect(shell,left))),1e-5)
        self.assertGreater(self.g.volume(self.g.intersect(shell,right)),.02)
        expected=self.g.box((-2.825,-8.52,27.79),(15,11,21))
        self.assertLess(abs(self.g.volume(self.g.cut(expected,self.model.plug_clearance))),.01)

    def test_thick_retainer_and_contact_surfaces_are_preserved(self):
        from build_robot_r3 import Model as R3
        old=R3(json.loads((BASE/'parameters_r3.json').read_text())).build()
        regions={'board_retainer':None,'front_shell':self.model.ycyl(0,58,-14,-9.3,18.89)}
        for name,region in regions.items():
            a=old.parts[name][0];b=self.model.parts[name][0]
            if region is not None:a=self.g.intersect(a,region);b=self.g.intersect(b,region)
            difference=self.g.volume(self.g.cut(a,b))+self.g.volume(self.g.cut(b,a))
            self.assertLess(abs(difference),.15,name)

    def test_complete_color_inventory(self):
        expected={'white':{'front_shell','rear_cover','board_retainer','arm_waving','arm_resting'},
                  'teal':{'ear_left','ear_right','foot_pad_left','foot_pad_right','scarf','antenna_ball'},
                  'charcoal':{'screen_bezel','hand_waving','hand_resting','antenna_stem'}}
        for color,names in expected.items():
            self.assertEqual({n for n,(_,c) in self.model.parts.items() if c==color},names)
        self.assertEqual(len(self.model.parts),15)

    def test_main_shell_front_lip_points_up_in_print_orientation(self):
        # A tagged cube translates the front and rear plane datums through
        # exactly the rotation used by the exported standalone shell STL.
        import trimesh
        probe=trimesh.creation.box(extents=(1,23.5,1))
        probe.apply_translation((0,-1.75,58)) # Y = -13.5 .. +10
        rotated=print_mesh(probe,self.model.print_rotations['front_shell'])
        # Rotation is X-only. Front plane becomes the HIGH plane in R4.
        matrix=np.eye(4)
        for axis,angle in zip(np.eye(3),self.model.print_rotations['front_shell']):
            if angle:matrix=trimesh.transformations.rotation_matrix(np.radians(angle),axis)@matrix
        points=trimesh.transform_points(np.array([[0,-13.5,58],[0,10,58]]),matrix)
        self.assertGreater(points[0,2]-points[1,2],23.)
        self.assertTrue(rotated.is_watertight)

    def test_terminated_cable_can_be_loaded_from_the_rear(self):
        # A terminated cable cannot be threaded through a 5.6 mm closed exit.
        # The rear-cover-off opening must accept the entire bent cable proxy.
        m,g=self.model,self.g
        shell=m.parts['front_shell'][0]
        for dy in (0,2,5,8,10,12,16,20,30,40):
            volume=g.volume(g.intersect(shell,g.move(m.cable_path,(0,dy,0))))
            self.assertLess(abs(volume),.01,(dy,volume))

    def test_cover_cable_notch_is_open_at_its_lower_edge(self):
        # A closed hole in the removable cover would still require threading
        # the terminated cable. The lower door must project as one open outline.
        lower=self.g.clip(self.model.parts['rear_cover'][0],2,upper=16.5)
        section=self.g.rotate(lower,(90,0,0)).project()
        self.assertGreater(section.area(),20)
        self.assertEqual(len(section.to_polygons()),1,'Cable notch must reach the cover edge')

    def test_generated_project_contains_petg_profile_and_no_pla_overrides(self):
        import trimesh
        if self.baseline:
            from build_bambu_3mf import write_project
        else:
            from build_bambu_r4 import write_petg_project as write_project
        mesh=trimesh.creation.box(extents=(5,5,2));mesh.apply_translation(-mesh.bounds[0])
        entries=[{'name':'board_retainer','mesh':mesh,'source':'tests/box.stl',
                  'post_rotation_deg':[0,0,0],'translation':[100.,100.,0.],'support':False}]
        with tempfile.TemporaryDirectory(prefix='c3-r4-test-') as directory:
            path=Path(directory)/'test.3mf'
            write_project(path,entries,'#F1ECE7','PETG configuration test')
            with zipfile.ZipFile(path) as z:
                p=json.loads(z.read('Metadata/project_settings.config'))
                self.assertEqual(p['filament_type'],['PETG'])
                self.assertEqual(p['nozzle_temperature'],['255'])
                self.assertEqual(p['textured_plate_temp'],['80'])
                self.assertEqual(p['filament_max_volumetric_speed'],['8'])
                self.assertEqual(p['filament_flow_ratio'],['0.95'])
                self.assertEqual(p['support_top_z_distance'],'0.3')
                self.assertEqual(p['support_object_xy_distance'],'0.4')
                f=json.loads(z.read('Metadata/filament_settings_1.config'))
                self.assertEqual(f['inherits'],'Generic PETG @BBL A1')
                self.assertEqual(f['filament_type'],['PETG'])
                self.assertEqual(f['fan_min_speed'],['40'])
                model=ET.fromstring(z.read('Metadata/model_settings.config'))
                self.assertEqual(model.find('object/metadata[@key="enable_support"]').attrib['value'],'0')


if __name__=='__main__':unittest.main()
