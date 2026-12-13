# SPEX Rover Basestation

Control system for the RIT SPEX rover. Reads game controllers, a SpaceMouse,
and a keyboard; encodes their state with the shared rover protocol; and sends
it to the rover over XBee radio (or UDP when no radio is present). Telemetry
from the rover is decoded and shown in a tkinter GUI.

```
                      XBee radio / UDP

  +----------------+  ----------------->  +-----------------+
  | BASESTATION    |   controller data    |  ROVER (ROS 2)  |
  | (Raspberry Pi) |  <-----------------  |  (Jetson Orin)  |
  +----------------+   telemetry          +-----------------+
          |                                       |
          +--------- lib/rovers-protocol ---------+
                    (shared git submodule)
```

The wire format lives entirely in
[rovers-protocol](https://github.com/rit-spex/rovers-protocol)
(`protocol.yaml`). This repo never defines message bytes itself.

## Setup

Requires Python 3.10+.

```bash
git clone --recurse-submodules https://github.com/rit-spex/rovers-basestation
cd rovers-basestation
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

On Linux, install the SpaceMouse udev rule so the HID reader can open
the device without root:

```bash
sudo cp tools/spacemouse.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=hidraw --subsystem-match=usb
```

Replug the SpaceMouse after installing the rule.

## Running

```bash
python -m basestation
```

With no XBee radio attached it automatically runs in **UDP simulation mode**,
sending to the same loopback ports the `rovers-ros` `xbee_udp` node listens
on, so you can test end-to-end against the ROS stack on one machine.

To run without physical controllers, add simulated input devices:

```bash
python -m basestation --sim-inputs
```

This adds a **Sim Inputs** tab inside the main basestation window with
sliders and buttons for the Xbox sticks, triggers, buttons and drive mode,
plus N64, SpaceMouse, and a full on-screen keyboard whose mapped
life-detection keys are highlighted. The XBee link is simulated over UDP in
the same way. The simulated N64 is disabled by default; tick **Enable
simulated N64** to use it.

When launched with `rovers-ros/scripts/sim.sh`, the same controls also
appear in Gazebo under **Simulation Control → Sim Inputs**. The Gazebo
panel sends small JSON datagrams to the basestation on
`127.0.0.1:47813` (`BASESTATION_SIM_CONTROL_PORT`), so the protocol
encoding remains in the basestation and is not duplicated in C++.

Gazebo includes a **Simulation Control** panel directly in the Gazebo window
(loaded from the world GUI plugin):

- Choose the Gazebo rover build. The selection is saved and can be applied
  with **Restart simulation** (restarts only Gazebo and the rover stack).
- Enable arm backdrive and move each joint with a slider. Backdrive bypasses
  the IK target stream; disabling it synchronises the IK target to the
  backdriven pose.

The simulation banner has the module mode selector: **None**, **Arm**,
**Life Detection**, and **Autonomous**. Keyboard bindings follow the mode:
Life Detection shows the life keys, and Arm shows the arm bindings in both
the panel view and the simulated keyboard tab.

The robot hardware configuration itself is a Gazebo setting, not a
basestation setting. Launch the rover stack with `robot_config` (see the
`rovers-ros` simulation launch) and the basestation will follow the reported
subsystem telemetry.

To keep the simulated Xbox/N64/keyboard but drive with the physical
SpaceMouse (sent to the rover over the normal link):

```bash
python -m basestation --sim-inputs --real-spacemouse
```

### SpacePilot LCD

The SpacePilot's 240x64 monochrome LCD is driven through the optional
[jtsiomb/3dxdisp](https://github.com/jtsiomb/3dxdisp) library. Only the
SpacePilot (USB `046d:c625`) has an LCD; SpaceMouse Wireless, SpaceMouse
Pro, and SpaceNavigator models are displayless, so the basestation logs
that the LCD is unavailable and keeps running normally. Prepare the Pi
once:

```bash
./tools/setup_spacemouse_lcd.sh
```

That script installs the build dependencies, writes
`/etc/udev/rules.d/3dxdisp.rules` for USB ID `046d:c625`, installs
`tools/spacemouse.rules` as `/etc/udev/rules.d/99-spacemouse.rules`,
compiles `lib3dxdisp.so` (upstream only builds a static archive), and runs
`ldconfig`. Pillow comes from `requirements.txt`. Then:

```bash
python -m basestation                  # LCD status starts automatically
python tools/spacemouse_lcd.py --probe     # library + device check
python tools/spacemouse_lcd.py --text "hello rover"
```

The live screen refreshes three times per second. In Arm mode it shows a
four-column split: SpaceMouse axes, joint angles with per-joint lock and
homing icons, mode/limit buttons, and action/state rows. Other modes show
the link, drive speed, SpaceMouse axes, and Xbox sticks. While the rover is
E-stopped, or before telemetry arrives and after it goes stale (2.5 s), the
whole screen shows a centered bold `RIT SPEX ROVERS` splash with
`Basestation` beneath it. `tdx_update` is a
burst of blocking HID feature reports, so it runs on its own thread and never
on the 40 ms control loop. Everything is optional: without the library,
Pillow, or the device the basestation logs it and keeps running.

### SpacePilot buttons

The SpacePilot's 24-bit button report is bridged into the normal keyboard
state machine, so the buttons follow the active mode's bindings:

| SpacePilot button | Keyboard equivalent |
| --- | --- |
| `1`-`6` | `1`-`6` |
| `Shift` | Left Shift |
| `Top` (T) | Up arrow (gripper up in Arm mode) |
| `Front` (F) | Down arrow (gripper down in Arm mode) |
| `Esc` (bit 10) | Esc (hold to mute transmission) |
| `3D Lock` (bit 19) | `L` (lock all joints in Arm mode) |

In Arm mode `1`-`5` toggle joint locks, `Shift`+`1`-`5` home joints, and
`3D Lock` locks all joints. In Life Detection mode `1`-`6` fire pumps 1-6.
`Esc` mutes transmission in every mode, exactly like the keyboard Esc.
Other buttons remain in the `buttons` value sent to the rover but have no
local binding.

The main basestation Arm panel shows a numbered joint table with each
joint's current angle, motor lock (`X`), and a `MOVE` flag that lights
when the angle changed in the last 0.25 seconds, an end-effector pose
table (Cartesian XYZ and roll/pitch/yaw), and colored key/status chips for
limit types, target locks, and actions. Mode toggles (Planar and the target
locks) latch on the key edge and stay green after release; rover telemetry
still resyncs them. The rover publishes the measured pose in the `arm_pose`
telemetry packet; until the first one arrives the pose table shows
placeholders.

Example readout with the rover connected (angles in degrees, pose position
in inches, rotation in degrees):

```
  # JOINT   ANGLE LOCK MOVE
  1 Base     12.3  [x]  [ ]
  2 Shldr   -45.0  [ ]  [x]
  3 Elbow    67.9  [ ]  [ ]
  4 WstBnd   12.0  [ ]  [ ]
  5 WstTst   -8.0  [x]  [ ]
  6 Gripper  25.0  [ ]  [ ]

ERROR: -----

Limits & Locks
[F] Flipped   | [P] Planar
[I] Pos Lock  | [O] Ori Lock

Actions
[F] Flipping  | [H] Home All
[G] Guide     | [R] Rest
[Z] Zenith    | [S] Solenoid

Lock: 1-5   Lock All: L
Home: Shift+1-5

ARM TELEMETRY: LIVE
Last: 17:45:36   |  00s ago

END EFFECTOR POSE
|A|    X |     Y |     Z |
|T| 22.5 | -11.0 |  18.3 |
|R|  1.1 |  -1.9 |  89.5 |
```

Headless (service / no display):

```bash
XBEE_NO_GUI=1 python -m basestation
```

Headless mode refuses the UDP fallback: if the XBee cannot be opened it exits
non-zero (systemd restarts it until the radio is back). Set
`BASESTATION_SIMULATION=1` to run headless simulation on purpose.

### Autoboot

`auto_boot/` starts the basestation at boot, GUI included. It launches
immediately, so the window comes up and shows "Waiting for rover
telemetry..." until the rover answers — it does not block on the radio.

```bash
./auto_boot/setup.sh                     # rebuild .venv
./auto_boot/setup.sh --install-service   # write + enable the systemd unit
```

The helper takes flags when a deployment needs different behavior:

```bash
.venv/bin/python3 auto_boot/auto_boot.py --wait      # block for the rover ping first
.venv/bin/python3 auto_boot/auto_boot.py --headless  # no GUI
```

The generated systemd unit exports `DISPLAY=:0`, `XAUTHORITY`, and
`XDG_RUNTIME_DIR` so the GUI can appear under the service. If no X server
is reachable it falls back to the headless display automatically.

## Controls

| Input | Action |
|-------|--------|
| Xbox left/right stick (Y) | drive |
| Xbox LT / RT | trigger buttons |
| triple-click both Xbox triggers within 1.5 s | re-arm the rover after a heartbeat E-STOP (same as Enter) |
| hold START + Xbox LB / RB | autonomous state -1 / +1 |
| hold SELECT + D-pad up/down | reverse mode on/off |
| hold START + D-pad left/right | decrease/increase drive speed by 25% |
| Xbox HOME or N64 START | quit (sends QUIT to the rover) |
| hold Esc (keyboard or Sim Inputs keycap) | stop transmitting to the rover; release to resume |
| keyboard Enter (triple-click within 1.5 s) | re-arm the rover after a heartbeat E-STOP (works in every mode) |
| keyboard Q/A F/G T/Y U/I E/D W/S H O/P K R/J L N/M B V Z/X/C F1 | life detection controls (Life Detection mode) |
| keyboard 1-9, 0 | pumps 1-10 at 100% while held, 0% on release (Life Detection mode) |
| keyboard F / H / V / P / G / I / O | arm flip / home / PnP / planar / guide / position lock / orientation lock (Arm mode) |
| keyboard Z | zenith straight-up test pose (Arm mode) |
| keyboard L | lock all joints; locks only, never unlocks (Arm mode) |
| keyboard R | Rest mode placeholder, rules TBD (Arm mode) |
| keyboard 1-5 | toggle joint lock 1-5 (Arm mode) |
| keyboard Shift+1-5 | home joint 1-5 (Arm mode) |
| keyboard Left / Right | jog the arm base (Arm mode) |
| keyboard Up / Down | drive the gripper (Arm mode) |
| keyboard PageUp / PageDown | previous / next basestation page (every mode) |
| keyboard Shift+PageUp / Shift+PageDown | previous / next module panel (Life Detection mode) |
| SpaceMouse | 6DOF arm control |

### Arm page

The **Arm** tab puts the Arm panel on the left and a 4x4 ToF distance
grid on the right. Each cell is colored on a blue-to-red scale for
0 to 25.4 inches; cells without a reading stay gray and show `- in`. The
panel reads `tof_1` through `tof_16` (or `tof_distance_1` through
`tof_distance_16`, or a sixteen-value `tof` list).

### Spectrometer page

The **Spectrometer** tab puts the Spectrometer panel on the left and the
spectrum plot in the right two thirds. The panel contains the top-three
local maxima plus the spectrometer state/result/peak summary. Peaks are
ranked by their own height, not by absolute intensity, so a bright
background does not hide smaller features. The area under the curve is
filled in approximate visible-spectrum colors based on each wavelength.
PageUp/PageDown cycle the notebook pages in every mode.

The sweep arrives in the `spectrum` telemetry message. `start_nm` and
`step_nm` define the wavelength axis, and `counts_0` through `counts_63`
carry 0-255 intensity samples. The page shows a waiting message until the
first complete sweep arrives.

### Telemetry page

The **Telemetry** tab shows the BMS and Sensors cards side by side. The
BMS card displays pack voltage, the six cell voltages and percentages
(percentages in bold), and the current-sense lines for the 4x 36 V,
4x 24 V, 2x 12 V, and 2x 5 V rails. The Sensors card displays the GPS
position/fix and the 9-DOF IMU orientation plus its accel, gyro, and
magnetometer axes.

The page reads these telemetry keys:

```text
battery_voltage, battery_percent,
cell_1_voltage ... cell_6_voltage, cell_1_percent ... cell_6_percent,
current_36v_1 ... current_36v_4, current_24v_1 ... current_24v_4,
current_12v_1 ... current_12v_2, current_5v_1 ... current_5v_2,
gps_latitude, gps_longitude, gps_altitude, gps_speed, gps_fix,
gps_satellites,
imu_roll, imu_pitch, imu_yaw,
imu_accel_x/y/z, imu_gyro_x/y/z, imu_mag_x/y/z
```

Both cards render their full layout immediately, before the first telemetry
packet, and use `-` for any field the rover has not sent yet. The Arm,
Autonomous, Life Detection, and Spectrometer panels follow the same rule:
their tables and readouts stay in place with `-` placeholders until the
first packet arrives.

### Basestation panels and Life Detection page

A status pill at the right edge of the notebook tab strip shows the rover
state: red *Not Connected*, yellow *E-Stopped*, and green *Ready*.

The Basestation tab keeps the detailed module panel beside the Inputs
panel. The module panel follows the selected mode (Arm, Autonomous, or
Life Detection); in Arm mode it shows the joint/pose table and arm
controls. In Life Detection mode, **Shift+PageUp** / **Shift+PageDown**
cycle the module panel through:

- **Life Scooper** - scooper, lift, auger, and wiper key chips plus the
  scoop/auger/wheel angle table.
- **Life Carousel** - carousel controls and the carousel/environment
  ITEM/VALUE/UNITS table.
- **Life Reservoir** - pump/stepper key chips, the compact eight-pump
  output table, and the eight-temperature table.

The **Life Detection** tab remains as a three-column page built from the
same panel modules: Scoopers/Auger, Reservoir/Pumps, and
Carousel/Environment. The Spectrometer panel lives only on the
Spectrometer page.

Key chips are green while their key is held.

- **PUMPS** - full/zero output for DC pumps 1-8. Hold number keys `1`-`8`
  to run a pump at 100%; release to drop it to 0%. Keys `9` and `0` run
  the two stepper pumps.
- **TEMPERATURES** - eight probes in a compact two-band table.
- **ENVIRONMENT / SPECTROMETER** - humidity, ultrasonic distance, pump
  duty, heater, halogen, faults, and the spectrometer result/peak.

The `pump_bitmask` telemetry field is now 16 bits so it can report all ten
pump outputs. `F1` selects the next spectrometer profile (moved off `0` so
that `0` can run the second stepper).

Drive speed starts at **0%**, so the sticks stay neutral until you hold
START + D-pad right to raise it. The Xbox readout shows the scaled `Signal`
row and the raw `Sticks` row, so stick motion is visible even at 0%. The
sticks use a signed 2.3-exponent response curve, which keeps small
movements gentle while leaving full deflection unchanged. While the rover
reports E-STOP, drive speed is forced back to **0%**.

Keyboard settings follow the selected module mode: Life Detection mode uses
the life keys, Arm mode uses the arm bindings derived from
`invKin202627` (camera and test-overlay keys stay local and are not sent).
The basestation owns the key-to-action map: arm actions are sent over the
link as per-action press states (0 = idle, 1 = just pressed, 2 = held,
3 = just released), not as a key bitmask, so the rover only reacts to
"just pressed". Enter is a global operator key: it is sent on the `operator` message
regardless of the selected mode and clears a heartbeat E-STOP on the rover.
Triple-click Enter within 1.5 seconds to send the pulse; each click must be
pressed and released, so holding the key does not count. Single presses do
nothing. Triple-clicking both Xbox triggers within 1.5 seconds sends the same
pulse. The rover only accepts it while heartbeats are live, so press Enter again
after the link recovers. A hardware/Teensy E-STOP is not cleared by Enter.

The radio is one shared channel, so idle state is not sent:
a stream (Xbox drive, SpaceMouse, keyboard, arm states) is sent every cycle
while it is active, and when it returns to idle the idle value is repeated for
a short burst (5 frames) so a dropped frame cannot leave the rover holding the
last drive command or held jog. Edges and auto-state changes go out once as
they happen. `L` is basestation-only: it is never encoded into `arm_state`, and
is expanded into the individual joint-lock actions before transmission.

Holding Esc mutes everything the basestation transmits, including heartbeats.
Frames produced while it is held are dropped, not queued, so releasing Esc
resumes normal sending with the current input state; nothing is replayed.
Telemetry is still received and shown while muted. Holding Esc past the
rover's heartbeat timeout latches its normal heartbeat E-STOP on purpose;
after releasing, press Enter to re-arm. Esc never quits or closes the
basestation.

If an input device disconnects, the basestation no longer quits. It stops
transmitting for 5 seconds (including heartbeats) while still receiving
telemetry, then resumes normal sending. This is long enough for the rover's
1 s heartbeat timeout to latch its E-STOP, so press Enter to re-arm after the
window. A second disconnect restarts the 5 second window; reconnecting early
does not shorten it.

The Gazebo rover stack takes a `robot_config` launch argument (`drivebase`,
`arm_drivebase`, or `life_drivebase`) and reports it over telemetry.

The Arm panel has an **ERROR** row that shows the last arm command
rejection, such as `Octant 5 requires Planar - press P` or `Planar needs the
base within +/-5 deg`. The rover sends the error code and argument in the
`arm_status` telemetry message; the basestation renders the text. The banner
clears on the next successful arm command, and re-appears on every repeated
press of a failing key.

Unplugging an input device pauses transmission for 5 seconds instead of
quitting; the app keeps running and receiving telemetry. Xbox HOME, N64
START, closing the window, and Ctrl+C still quit and send QUIT.

## Module map

```
basestation/
  app.py         control loop + main()
  devices/       operator input/output adapters:
                 gamepads.py (Xbox/N64 reading, mode flags, hotplug),
                 keyboard.py (life/arm keys with press states),
                 spacemouse.py (HID reader),
                 spacemouse_lcd.py (SpacePilot LCD driver),
                 simulated_input_devices.py (simulated controllers +
                 UDP control for --sim-inputs)
  arm_view/      standalone 3D renderer (not wired into the app)
  comms.py       XBee/UDP link, dedup, telemetry decode
  gui.py         tkinter GUI + headless fallback
  panels/        vertical info panels, one self-contained module each:
                 base.py, status.py, inputs.py, arm.py, autonomous.py,
                 bms.py, sensors.py, telemetry_render.py,
                 life_base.py, life_render.py,
                 life_scooper.py, life_carousel.py, life_reservoir.py,
                 spectrometer.py, spectrum_data.py, tof.py
                 (each panel owns its own display logic; base.py
                  holds the shared Text lifecycle/table/action helpers)
  pages/         notebook pages that arrange multiple panels side by side:
                 basestation_page.py (sidebar + module panels),
                 arm_page.py (Arm panel + ToF 4x4 grid),
                 life_page.py (three Life columns),
                 spectrometer_page.py (Spectrometer panel + plot),
                 telemetry_page.py (BMS + Sensors cards),
                 sim_inputs_page.py (on-screen simulation controls)
  protocol.py    shared rovers-protocol import shim
tools/           debug_gamepad.py, gps_reader.py, spacemouse_lcd.py,
                 setup_spacemouse_lcd.sh
auto_boot/       boot helper + systemd service (starts the GUI)
tests/           wire-format and behavior tests
```

## Configuration

Everything shared (ports, message IDs, timing, controller mappings) comes
from `protocol.yaml` in the submodule. Environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `XBEE_NO_GUI` | off | headless mode |
| `BASESTATION_SIMULATION` | off | force UDP simulation even with a radio |
| `BASESTATION_SIM_INPUTS` | off | use on-screen simulated controllers |
| `BASESTATION_REAL_SPACEMOUSE` | off | with sim inputs, read the physical SpaceMouse |
| `XBEE_PORT` / `XBEE_BAUD` | from protocol.yaml | XBee serial port settings |
| `XBEE_JOYSTICK_RAW_MODE` | `signed` | set `unsigned` for 0-255 stick adapters |
| `XBEE_TRIGGER_THRESHOLD` | `0.05` | trigger press threshold (0-1) |
| `ROVER_PROTOCOL_TRACE` | on in simulation | log every tx/rx packet |

## Ports (UDP simulation)

| Port | Direction | What |
|------|-----------|------|
| 5005 | basestation -> rover | encoded controller messages |
| 5002 | rover -> basestation | encoded telemetry |

* Please let a maintainer know if you change these ports on either end

## Testing

```bash
pip install pytest
pytest
```

## Known gaps

- Arm control modes ([#20](https://github.com/rit-spex/rovers-basestation/issues/20))
  need a new to-rover message in `protocol.yaml` first; not implemented here.
