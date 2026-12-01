"""Measured-hardware regressions; run with python3 -m unittest discover -s cad.

ROBOT_REVISION=1 runs the same requirements against the frozen R1 generator
to demonstrate the USB/insert failures that prompted this revision.
"""
import importlib
import json
import os
from pathlib import Path
import unittest


BASE=Path(__file__).parent


class Revision2HardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        revision=os.environ.get('ROBOT_REVISION','2')
        module=importlib.import_module('build_robot' if revision=='1' else 'build_robot_r2')
        parameters=BASE/('parameters.json' if revision=='1' else 'parameters_r2.json')
        cls.model=module.Model(json.loads(parameters.read_text())).build()
        cls.g=cls.model.g

    def test_actual_left_offset_plug_has_half_mm_clearance(self):
        # Measured 14.65 flare, 9.0 socket aligned to its left edge. A 14x10x20
        # provisional overmould requires a 15x11x21 cavity at x=-2.825.
        expected=self.g.box((-2.825,-8.52,27.79),(15.,11.,21.))
        missing=self.g.volume(self.g.cut(expected,self.model.plug_clearance))
        self.assertLess(abs(missing),.01,'Left-shifted cable head lacks the promised clearance')

    def test_three_shared_posts_clear_full_depth_m3_pockets(self):
        m=self.model
        self.assertTrue(hasattr(m,'shared_mounts'),'R1 has independent M2 cover/retainer posts')
        self.assertEqual(len(m.shared_mounts),3)
        shell=m.parts['front_shell'][0]
        for x,z in m.shared_mounts:
            pilot=self.g.cylinder((x,-2.29,z),(x,4.51,z),1.98)
            self.assertLess(abs(self.g.volume(self.g.intersect(shell,pilot))),.01)
            floor=self.g.cylinder((x,-3.75,z),(x,-2.35,z),1.8)
            self.assertLess(abs(self.g.volume(self.g.cut(floor,shell))),.01,'Blind hole floor is missing')

    def test_m3_16_screws_pass_all_three_parts_without_bottoming(self):
        m=self.model
        self.assertTrue(hasattr(m,'shared_mounts'),'Shared M3 joint is absent')
        for x,z in m.shared_mounts:
            shank=self.g.cylinder((x,-1.5,z),(x,14.49,z),1.5)
            head=self.g.cylinder((x,14.51,z),(x,17.5,z),2.75)
            for name in ('front_shell','board_cradle','board_retainer','rear_cover'):
                s=m.parts[name][0]
                self.assertLess(abs(self.g.volume(self.g.intersect(s,shank))),.01,(name,'shank'))
                self.assertLess(abs(self.g.volume(self.g.intersect(s,head))),.01,(name,'head'))

    def test_r1_board_contact_surfaces_are_preserved(self):
        from build_robot import Model as R1
        old=R1(json.loads((BASE/'parameters.json').read_text())).build()
        # Only board-contact regions, not external mounting tabs, are frozen.
        regions={'board_cradle':(-14.,-9.30),'board_retainer':(-10.5,-5.31)}
        for name,(y0,y1) in regions.items():
            clip=self.g.cylinder((0,y0,58),(0,y1,58),18.89)
            a=self.g.intersect(old.parts[name][0],clip)
            b=self.g.intersect(self.model.parts[name][0],clip)
            difference=self.g.volume(self.g.cut(a,b))+self.g.volume(self.g.cut(b,a))
            # Identical Manifold reconstructions leave ~0.05 mm3 residue
            # at tangent faces; allow <0.15 mm3 over the entire contact region.
            self.assertLess(abs(difference),.15,name)

    def test_cassette_can_be_installed_from_the_rear(self):
        m,g=self.model,self.g
        for name,obstacle_names in (
                ('board_cradle',('front_shell','screen_bezel')),
                ('board_retainer',('front_shell','board_cradle','screen_bezel'))):
            obstacles=g.union(*[m.parts[n][0] for n in obstacle_names])
            for dy in (0,1,2,4,6,8,12,16,24,40):
                moving=g.move(m.parts[name][0],(0,dy,0))
                volume=g.volume(g.intersect(obstacles,moving))
                self.assertLess(abs(volume),.01,(name,dy,volume))

    def test_bezel_clears_measured_glass_and_remains_in_front(self):
        bezel=self.model.parts['screen_bezel'][0]
        glass=self.g.cylinder((0,-13.7,58),(0,-13.0,58),17.815)
        self.assertLess(abs(self.g.volume(self.g.intersect(bezel,glass))),.01)
        self.assertLessEqual(self.g.mesh(bezel).bounds[0,1],-15.59)


if __name__=='__main__':
    unittest.main()
