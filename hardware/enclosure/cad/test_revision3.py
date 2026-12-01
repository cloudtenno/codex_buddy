"""Hardware regressions for the corrected USB and reinforced R3 mounting.

ROBOT_R3_BASELINE=2 exercises these requirements against the frozen R2 model.
"""
import importlib
import json
import os
from pathlib import Path
import unittest

from geometry import radial

BASE=Path(__file__).parent


class Revision3HardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        revision=os.environ.get('ROBOT_R3_BASELINE','3')
        module=importlib.import_module('build_robot_r'+revision)
        cls.model=module.Model(json.loads((BASE/f'parameters_r{revision}.json').read_text())).build()
        cls.g=cls.model.g

    def assert_solid_contains(self,shape,probe,message):
        self.assertLess(abs(self.g.volume(self.g.cut(probe,shape))),.01,message)

    def test_usb_plug_cavity_is_on_screen_view_right(self):
        expected=self.g.box((2.825,-8.52,27.79),(15.,11.,21.))
        self.assert_solid_contains(self.model.plug_clearance,expected,'USB pocket is on the wrong side')
        self.assertGreater(self.g.mesh(self.model.socket_reference).center_mass[0],0)

    def test_selected_4_3_pilots_and_blind_floors(self):
        m=self.model;shell=m.parts['front_shell'][0]
        self.assertEqual(len(m.shared_mounts),3)
        for x,z in m.shared_mounts:
            pilot=m.ycyl(x,z,-.89,5.91,2.14)
            self.assertLess(abs(self.g.volume(self.g.intersect(shell,pilot))),.01)
            floor=m.ycyl(x,z,-2.35,-.95,1.8)
            self.assert_solid_contains(shell,floor,'Insert floor is missing')

    def test_front_seat_is_part_of_the_shell(self):
        from build_robot import Model as R1
        old=R1(json.loads((BASE/'parameters.json').read_text())).build()
        region=self.model.ycyl(0,58,-14,-9.3,18.89)
        expected=self.g.intersect(old.parts['board_cradle'][0],region)
        actual=self.g.intersect(self.model.parts['front_shell'][0],region)
        difference=self.g.volume(self.g.cut(expected,actual))+self.g.volume(self.g.cut(actual,expected))
        self.assertLess(abs(difference),.15,'Fitted front seat must be integrated without changing contact faces')
        self.assertNotIn('board_cradle',self.model.parts)

    def test_retainer_has_broad_axial_load_paths(self):
        # A 2.5 mm probe fits inside each 3 mm wall for the full working depth.
        # Replacing those walls with R2's 2 mm rods must fail this check.
        m=self.model;retainer=m.parts['board_retainer'][0]
        for angle in (30,150):
            x,z=radial(angle,20.9,58)
            probe=m.ycyl(x,z,-2,5.8,1.25)
            self.assert_solid_contains(retainer,probe,'Retainer still relies on narrow rods')

    def test_board_edge_lands_still_match_the_fitted_part(self):
        from build_robot import Model as R1
        old=R1(json.loads((BASE/'parameters.json').read_text())).build()
        region=self.model.ycyl(0,58,-10.5,-5.31,18.89)
        a=self.g.intersect(old.parts['board_retainer'][0],region)
        b=self.g.intersect(self.model.parts['board_retainer'][0],region)
        delta=self.g.volume(self.g.cut(a,b))+self.g.volume(self.g.cut(b,a))
        self.assertLess(abs(delta),.15)

    def test_m3_16_seats_and_shanks_match_the_revised_stack(self):
        m=self.model;cover=m.parts['rear_cover'][0]
        for x,z in m.shared_mounts:
            bearing=self.g.cut(m.ycyl(x,z,15.85,15.89,2.7),m.ycyl(x,z,15.8,15.95,1.8))
            self.assert_solid_contains(cover,bearing,'Under-head bearing seat must give a 10 mm clamp stack')
            shank=m.ycyl(x,z,-.1,15.89,1.5)
            head=m.ycyl(x,z,15.91,18.9,2.75)
            for name in ('front_shell','board_retainer','rear_cover'):
                for probe in (shank,head):
                    self.assertLess(abs(self.g.volume(self.g.intersect(m.parts[name][0],probe))),.01,name)

    def test_retainer_installs_over_the_connected_board(self):
        m,g=self.model,self.g
        central=m.ycyl(0,58,-10.17,-4.85,17.5)
        obstacles=g.union(m.parts['front_shell'][0],m.parts['screen_bezel'][0],
                          m.references['board_envelope_REFERENCE_ONLY'][0],central,
                          m.plug_clearance,m.cable_path)
        for dy in (0,.5,1,2,4,6,8,12,20,40):
            v=g.volume(g.intersect(obstacles,g.move(m.parts['board_retainer'][0],(0,dy,0))))
            self.assertLess(abs(v),.01,(dy,v))

    def test_bezel_keeps_the_36_23_opening_ahead_of_glass(self):
        m=self.model;bezel=m.parts['screen_bezel'][0]
        opening=m.ycyl(0,58,-15.61,-13.19,18.11)
        self.assertLess(abs(self.g.volume(self.g.intersect(bezel,opening))),.01)
        glass=m.ycyl(0,58,-13.7,-13.0,17.815)
        self.assertLess(abs(self.g.volume(self.g.intersect(bezel,glass))),.01)
        self.assertLessEqual(self.g.mesh(bezel).bounds[0,1],-15.59)


if __name__=='__main__':unittest.main()
