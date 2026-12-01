# Codex Buddy

A round desktop display for watching Codex work. A Python bridge reads session status on your Linux computer. An ESP32-C3 shows that status as an animated face, with a dot for each chat, a weekly allowance ring, and a clock. You can run the same face renderer on a computer before buying or flashing a board.

**Codex generated all original project code and enclosure geometry, from the host scripts and ESP32 firmware to the printable CAD models.** The project started from human-supplied design references, board measurements, and fit feedback. Codex wrote the parametric Python model, the exporters, and the checks. The display previews and enclosure illustrations were rendered from the project code. Third-party tools and libraries are credited in the guides.

![R4 enclosure rendered from its generated geometry](hardware/enclosure/output/revision-4/previews/assembled.png)

| I want to… | Start here |
| --- | --- |
| See the expressions | [Animated working face](assets/previews/working.gif) · [Expression sheet](assets/previews/contact-sheet.png) |
| Run the simulator, flash a board, or connect over USB or Wi-Fi | [Software and device setup](docs/setup.md) |
| Print or edit the 15-part robot | [R4 enclosure, print plates, and editable sources](hardware/enclosure/README.md) |
| Assemble the printed parts | [Eight-page illustrated guide](hardware/enclosure/output/pdf/C3-Robot-R4-PETG-Assembly-Guide.pdf) |
| Upload this package to GitHub | [Manual publishing instructions](docs/publishing.md) |

## What the display means

Working chats animate the face and gears. A question mark signals a request for input. A checkmark badge with a question mark signals a pending permission request. Answer either on the computer. Completed, idle, and unavailable sessions have their own expressions. The clock and daily quiet hours use the configured device timezone.

The bridge can observe chats loaded in the configured shared Codex App Server. Starting a CLI session with `buddy codex` adds event-level detail for approvals, questions, and working animations. A CLI-only “Implement this plan?” picker may be invisible to the bridge. Read the [integration notes](docs/codex-integration.md) for the tested protocol versions and coverage.

## Hardware and source

The v0.8.0 firmware targets the ESP32-2424S012N-I board with a 240 × 240 GC9A01 display and 4 MB flash. Build it locally with PlatformIO. USB supplies power and configuration. After provisioning, the board can receive status over Wi-Fi using a separate USB power supply.

The host code is in `bridge/`, the firmware in `firmware/`, and the shared C++ renderer in `shared/`. The desktop simulator, tests, and build helpers are in `simulator/`, `tests/`, and `scripts/`. The enclosure lives under `hardware/enclosure/` and can be built independently of the firmware.

## Release verification

The extracted firmware compiled for the ESP32-C3 and all five native C++ checks passed. Of 92 Python tests, 79 passed in the packaging environment. Its socket restrictions blocked the other 13 integration tests.

All 21 enclosure regression tests passed. Regenerating the model reproduced all 15 print STLs byte for byte. The three plates contain every printable part exactly once. Native slicer testing and a complete physical assembly are still pending.
