# Software and device setup

Run the commands from the extracted repository root on Linux. The simulator works without a board or a Codex login. Live monitoring needs a signed-in Codex installation with a running, accessible shared App Server. The host service instructions use systemd user services.

## Preview on the computer

Install Python 3.12 or later, uv, a C++17 compiler, CMake, pkg-config, and SDL2 development headers. On Ubuntu the native build packages are `build-essential cmake pkg-config libsdl2-dev`. The first bootstrap downloads the pinned Python dependencies and LovyanGFX source and builds the simulator.

```bash
python3 scripts/bootstrap.py
build/simulator/buddy-preview working
```

Press Escape to close the window. Try `question`, `approval`, or `idle_yawn` in place of `working`. To regenerate preview images, run `.venv/bin/python scripts/export_previews.py`. The desktop and device render the same face geometry.

## Flash the board and start USB monitoring

1. Connect the ESP32-2424S012N-I using a USB **data** cable. From the repository root, build the production image and list the available ports.

   ```bash
   .venv/bin/pio run -d firmware -e buddy
   .venv/bin/pio device list
   ```

2. Set `PORT` to the port printed for your board, then upload. The example uses a common Linux port name.

   ```bash
   PORT=/dev/ttyACM0
   .venv/bin/pio run -d firmware -e buddy -t upload --upload-port "$PORT"
   ```

3. Initialize private settings and start the bridge. If several Espressif devices are connected, use `buddy init --usb-serial YOUR_DEVICE_SERIAL` for this first initialization.

   ```bash
   .venv/bin/buddy init
   .venv/bin/buddy install-service
   .venv/bin/buddy health
   .venv/bin/buddy device-status
   ```

   `init` creates `.local/config.yaml` with generated host tokens. Set `codex_socket` there if your running shared server uses another control socket. Restart the service after editing the file. To run interactively on a host without a user service, use `.venv/bin/buddy serve` in a separate terminal. Run one bridge process per board.

4. Set the device timezone using a POSIX TZ string. This example selects UTC and a brightness of 180 on the 0–255 scale.

   ```bash
   .venv/bin/buddy provision --timezone UTC0 --brightness 180
   ```

   The default quiet period runs from 18:15 to 09:00 in the device timezone. To change it, use `buddy provision --schedule-enabled --quiet-start 22:00 --quiet-end 07:00` with the virtual environment active. To turn scheduling off, use `--no-schedule-enabled`.

To launch the optional event-observing CLI relay, run `.venv/bin/buddy codex -- --no-alt-screen`. The USB bridge owns the serial port while running. Stop the user service before a later USB flash and restart it afterward.

## Enable Wi-Fi

USB alone is sufficient to use Buddy. For wireless use, connect the computer and board to a trusted LAN on which the board can reach the computer. The ESP32-C3 uses 2.4 GHz Wi-Fi. Keep the bridge running. It serves a device-token-authenticated HTTP endpoint on the chosen private LAN address and keeps its control API on loopback.

1. After `buddy init`, run `umask 077` and `touch .local/wifi.private.yaml` in your terminal, then `chmod 600 .local/wifi.private.yaml`. Open that file in your editor and enter your own network values.

   ```yaml
   ssid: "YOUR_NETWORK_NAME"
   password: "YOUR_NETWORK_PASSWORD"
   ```

2. Enter the computer's LAN IPv4 address at the prompt. The example assumes the systemd user service is installed.

   ```bash
   read -r -p 'Bridge computer LAN IPv4 address: ' BRIDGE_LAN_IP
   .venv/bin/buddy wifi-init .local/wifi.private.yaml --bind "$BRIDGE_LAN_IP"
   systemctl --user restart codex-buddy.service
   .venv/bin/buddy wifi-provision .local/wifi.private.yaml
   .venv/bin/buddy device-status
   ```

3. Keep USB data connected until provisioning succeeds and the reported transport is `wifi`. The board can then use a USB power adapter. Fresh USB snapshots take over if a data cable is connected and Wi-Fi delivery fails for six seconds. Two valid wireless replies restore Wi-Fi.

Keep the `.local/` directory private. It holds the generated keys, network settings, and runtime state. Provision the Wi-Fi settings again if the host address or network changes.

## Subsequent wireless updates

For a board first flashed with the included dual-OTA partition layout, connect USB, run `.venv/bin/buddy ota setup`, then restart the bridge service. Build each new image locally and send the application image over the configured LAN.

```bash
.venv/bin/pio run -d firmware -e buddy
.venv/bin/buddy ota upload firmware/.pio/build/buddy/firmware.bin
.venv/bin/buddy ota status
```

Wait for a verified result for the submitted update. Keep the host's private OTA key and sequence state across updates.

## Checks and troubleshooting

After the first firmware build, reconfigure the native build so CMake finds the downloaded ArduinoJson headers for its snapshot test.

```bash
cmake -S simulator -B build/simulator
cmake --build build/simulator --parallel
bash scripts/test.sh -q
```

The automated tests exercise the Python bridge and native C++ code. Some use local HTTP or Unix sockets. Real-board checks in `scripts/` are separate maintenance tools and can restart services, reset a board, or change device settings.

- **USB absent** — Check the data cable, Linux serial-port permissions, and `pio device list`. Close other programs using the port.
- **Board connected, face unknown** — Check `buddy health` and the shared App Server socket. An unavailable runtime produces an unknown status.
- **No wireless updates** — Check the host LAN address, the listener port (8766 by default), and `buddy device-status` with USB connected. Keep the computer awake and the bridge running.

The host uses aiohttp, PyYAML, and pySerial. PlatformIO builds against Arduino-ESP32, LovyanGFX, and ArduinoJson. The simulator uses LovyanGFX and SDL2. Dependency versions are recorded in `requirements.lock` and `firmware/platformio.ini`.
