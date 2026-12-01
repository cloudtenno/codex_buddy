#!/usr/bin/env python3
"""Run measured-hardware regressions and save a portable result record."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]


def main():
    os.environ['ROBOT_REVISION']='2'
    os.environ.pop('ROBOT_R3_BASELINE',None)
    os.environ.pop('ROBOT_R4_BASELINE',None)
    capture=io.StringIO()
    suite=unittest.defaultTestLoader.discover(str(ROOT/'cad'),pattern='test_revision*.py')
    with contextlib.redirect_stdout(capture):
        result=unittest.TextTestRunner(stream=capture,verbosity=2).run(suite)
    sources=('cad/test_revision2.py','cad/build_robot_r2.py','cad/parameters_r2.json',
             'cad/test_revision3.py','cad/build_robot_r3.py','cad/parameters_r3.json',
             'cad/test_revision4.py','cad/build_robot_r4.py','cad/parameters_r4.json',
             'cad/export_robot_r4.py','cad/build_bambu_r4.py',
             'cad/export_robot_r3.py','cad/retainer_printability_r3.py',
             'cad/build_robot.py','cad/parameters.json','cad/geometry.py')
    record={'pass':result.wasSuccessful(),'tests_run':result.testsRun,
            'failures':len(result.failures),'errors':len(result.errors),
            'command':'python3 cad/run_revision4_tests.py',
            'source_sha256':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in sources},
            'test_output':capture.getvalue(),'physical_fit_verified':False}
    path=ROOT/'output/revision-4/regression-tests.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps({k:record[k] for k in ('pass','tests_run','failures','errors')}))
    if not result.wasSuccessful():raise SystemExit(1)


if __name__=='__main__':main()
