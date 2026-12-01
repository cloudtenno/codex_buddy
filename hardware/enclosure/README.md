# R4 robot enclosure

This 100 mm desktop robot houses the round ESP32-C3 display. Codex generated its 15 printable solids, plate layouts, mechanical checks, and assembly illustrations from Python. The model uses human-supplied board measurements and design references. Dimensions in the parameters, mesh exports, and assembly are in millimetres.

![Assembled robot and exploded view](output/revision-4/previews/design-sheet.png)

## Print the three plates

Open each 3MF **as a project** in Bambu Studio. Select a Bambu Lab A1 with a 0.4 mm nozzle and textured PEI plate, slice, and inspect the first layer and supports. Each plate takes one color of ordinary PETG. One spool at a time is sufficient.

| Plate | Parts |
| --- | --- |
| [White PETG](output/revision-4/bambu_3mf/C3-Robot-R4-White-A1-PETG.3mf) | 5 — front shell, rear cover, board retainer, and two arms |
| [Teal PETG](output/revision-4/bambu_3mf/C3-Robot-R4-Teal-A1-PETG.3mf) | 6 — two ears, two foot pads, scarf, and antenna ball |
| [Charcoal PETG](output/revision-4/bambu_3mf/C3-Robot-R4-Charcoal-A1-PETG.3mf) | 4 — screen bezel, two hands, and antenna stem |

For another slicer, use the [15 print-oriented STLs](output/revision-4/stl/) and [part orientation notes](output/revision-4/parts.csv). Use your printer and filament profiles. The [plate plan](output/revision-4/bambu_3mf/print-plan.json) records the original orientations, support assignments, and PETG settings. The board and cable meshes marked `REFERENCE_ONLY` in the assembly directory represent clearance volumes.

## Assemble

Follow the [illustrated assembly guide](output/pdf/C3-Robot-R4-PETG-Assembly-Guide.pdf) for the drawings, joint order, and cable route. Page 4 shows which hand fits each arm.

Gather three M3 × 16 mm socket-head screws, three M3 heat-set inserts (measured 4.65 mm OD × 5.73 mm long), the display board, and its USB-C cable. Heat-set the inserts into the empty shell's 4.3 mm pilots before fitting the electronics. With the screen facing you and USB pointing down, the socket sits on **your left**. Plug the cable into the board, load it from the rear, and lay the cable into the lower opening. The retainer and rear cover share the three screws.

The plug cavity allows for a nominal 14 × 10 × 20 mm overmould, a 4 mm cable, and a 12 mm bend radius. Check your plug dimensions and cable routing before tightening the cover.

## Edit or regenerate the CAD

Start with [R4 parameters](cad/parameters_r4.json) and the [R4 model generator](cad/build_robot_r4.py). The generator inherits geometry from earlier source modules. Run the commands **from this enclosure directory**, using CPython 3.12 on Linux. They write to `output/revision-4/`. Use a scratch copy when experimenting with parameters.

```bash
python3.12 -m venv .venv-cad
. .venv-cad/bin/activate
python -m pip install -r cad/requirements-r4.txt
mkdir -p deliverables
python cad/build_robot_r4.py --backend manifold
python cad/validate_robot_r4.py
python cad/build_bambu_r4.py
python cad/run_revision4_tests.py
```

The release uses Manifold for solid geometry and Trimesh for mesh export and checks. The generator writes print-oriented STLs, assembly-coordinate meshes, [individual STEP solids](output/revision-4/step/), and the [assembly STEP](output/revision-4/robot_assembly.step). These STEP files are faceted boundary representations. Change the Python parameters for dimension-driven edits. The optional CadQuery backend has not been validated for this release.

### Regenerate the illustrations

Install the DejaVu Sans fonts in their standard Linux location and provide a working VTK/OpenGL display. On headless Linux, run the VTK commands under `xvfb-run -a`. From the same environment, after generating the meshes:

```bash
python -m pip install reportlab cairosvg
python cad/render_robot_r4.py
python cad/render_usb_r4.py
python cad/render_assembly_guide.py
mkdir -p tmp/pdfs
python cad/build_assembly_guide.py
```

The PDF is written to `output/pdf/`. VTK and Pillow render the illustrations, ReportLab lays out the guide, and CairoSVG rasterizes the USB orientation diagram. The plates use settings based on Bambu Studio's A1 Generic PETG profiles. [Manifold](https://github.com/elalish/manifold) · [Trimesh](https://github.com/mikedh/trimesh) · [Bambu Studio profiles](https://github.com/bambulab/BambuStudio/tree/master/resources/profiles/BBL)

## What has been checked

The [geometry report](output/revision-4/validation.json) covers connected and watertight solids, STEP topology, fastener clearance, insertion paths, and cable loading. The [plate report](output/revision-4/bambu_3mf/validation.json) records packing and inventory checks. The [regression record](output/revision-4/regression-tests.json) covers 21 tests across the inherited and R4 geometry. Native Bambu Studio slicing and full physical assembly remain unverified.
