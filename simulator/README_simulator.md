# Driving Lesson Simulator

A 3D driving-school simulator for a **manual car**, made for an STM32 steering-wheel and
pedal rig, and it also works with just a keyboard. You get a small town with traffic lights,
AI traffic, a hill and a car park, plus 9 lessons where an "examiner" marks your
faults and gives you tips, the way a real driving test does.

| Chase view at a signal junction | Cockpit view with rear-view mirror |
|---|---|
| ![](docs/chase.png) | ![](docs/cockpit.png) |
| **Hill start** | **Reverse bay parking** |
| ![](docs/hill.png) | ![](docs/parking.png) |

## 1. Install and run (Windows, Mac or Linux)

1. Install **Python 3.10 to 3.13** from python.org. On Windows, tick *"Add Python to PATH"*.
2. Unzip this folder, open a terminal in it and run:

   ```
   pip install -r requirements.txt
   python run.py
   ```

   On Windows you can also just double-click **`run_windows.bat`**.

It needs about 150 MB of libraries (Ursina, which runs on the Panda3D engine, plus pyserial).
It should run on an ordinary laptop with integrated graphics. If it feels slow, set
`SHADOWS = False` in `sim/config.py`.

## Easier driving: beginner mode and the on-screen coach

Both are switches on the main menu.

* **Beginner mode (automatic clutch)**: the car works the clutch for you. You only use the
  gas, the brake, the steering and the gear keys, and the car can't stall. A **hill-hold**
  also stops it rolling back while you're on the gas. Lessons 1 and 2 always use the real
  clutch, because that is what they teach. The other faults are still marked.
* **On-screen coach** (on by default): a big prompt above the dashboard tells you the one
  next thing to do, such as *PUSH THE CLUTCH DOWN, SELECT 1st GEAR*, *SIGNAL LEFT NOW (Z)*,
  *CHANGE UP TO 2nd*, or *RED LIGHT - STOP BEFORE THE WHITE LINE*. Safety prompts are red.
  The **pedal diagram** (bottom right) lights up the pedal to use and says PUSH, LIFT, HOLD
  or EASE. The **gear diagram** (bottom left) shows your current gear in blue and flashes
  the gear to select in green.

## Easy mode (only 4 pots wired)

Set in `sim/config.py` (`EASY_MODE = True`, the default in this version) or switch it on the main menu.

* The engine is always running, the gearbox is automatic, the seatbelt is always on and the handbrake is always off.
* Only steering, gas and brake are used. The clutch pot is read but ignored.
* The board's button, joystick and gear fields are ignored, so floating pins can't do anything. The
  firmware does not need changing. The keyboard keys for ignition, seatbelt, handbrake and gears are disabled too.
  Indicators (Z / X), horn (H) and the camera keys still work from the keyboard.
* **Reverse**: stop the car, hold the brake nearly fully down for 1.5 s. The HUD gear switches between
  D and R. Release the brake and press the gas. Do the same to go back to Drive.
  Tune with `EASY_REVERSE_BRAKE` and `EASY_REVERSE_HOLD_S` in `sim/config.py`.
  Note: holding the brake fully at a red light for more than 1.5 s also flips to Reverse; ease off the brake a little.
* Lessons 1 and 2 (clutch and gears) always use the manual car, so they need a keyboard.
  Set `EASY_MODE = False` for the full manual car.

## 2. Keyboard controls (no hardware needed)

| Key | Action |
|---|---|
| W / Up | accelerator |
| S / Down | brake |
| A D / Left Right | steering (it re-centres on its own) |
| **Left Shift** or Q | clutch **down** (hold). When you let go it comes up *slowly*, so you can feel the biting point |
| **E** | hold the clutch **at the biting point** |
| 1-5, R, N | gears (push the clutch down first or the gearbox crunches) |
| Space | handbrake on / off |
| I / O | start / stop the engine |
| Z / X | left / right indicator (press again to cancel) |
| B | seatbelt |
| H | horn |
| V | chase camera / cockpit view |
| M | rear-view mirror on / off |
| F1 | help, F5 re-centres the rig's steering |
| Esc | pause: resume, finish and get a report, restart, or go to the menu |

## 3. What makes it feel like a real manual car

* **Graphics**: sunlight with real-time shadows from buildings, trees, lamps and cars,
  textured asphalt with cracks, tiled pavements with kerbs and rounded corners, buildings
  with window facades and roof parapets, street lamps, low-poly trees, a cloudy sky and
  distance haze. The cars have shaped bodies, glass, wheels that turn and roll, and working
  brake, reverse and indicator lights.

* **Engine and clutch physics** (`sim/vehicle.py`): a torque curve, idle control, and a clutch
  with a real **biting point**. If you let the clutch up too fast without gas, the car
  **stalls**. If you let it up slowly, the car creeps forward. You can slip it, ride it, and
  over-rev it.
* **Gearbox**: 5 gears plus reverse. If you change gear without the clutch, it crunches and
  stays in neutral. If the gear is too high, the engine labours.
* **Hill**: a 10 % slope with real gravity. Without the handbrake or the right amount of
  clutch and gas, you roll back.
* **Brakes, aerodynamic drag, rolling resistance** and kinematic steering with a 35° lock.
* **Town** with two-lane roads, centre and edge lines, kerbs with rounded corners, zebra
  crossings, stop lines, **5 junctions with traffic lights**, buildings, trees and speed signs.
* **AI traffic** that keeps its lane, stops at red lights and queues behind other cars,
  including yours.
* **Rear-view mirror**, cockpit view with a turning steering wheel, a dashboard (speed, rpm,
  gear, pedal bars with the biting point marked, indicators, handbrake/seatbelt/engine
  lamps) and a minimap with the route.
* **Engine sound** that follows the rpm, plus indicator ticks, the starter motor, a stall
  sound and a gear crunch.

## 4. Lessons

| # | Lesson | What you practise |
|---|---|---|
| 1 | Cockpit drill & moving off | seatbelt, clutch, start the engine, 1st gear, signal, **biting point**, handbrake, move off, stop, secure the car |
| 2 | Changing gears | 1 → 2 → 3 → 4, then change down and stop |
| 3 | Steering & lane keeping | a lap of a town block, keeping to the middle of your lane (you get a lane-keeping grade) |
| 4 | Turning at junctions | left and right turns with Mirror-Signal-Manoeuvre and the right turning speed |
| 5 | Traffic lights | stop behind the line on red, go on green, with traffic |
| 6 | Hill start | move off uphill without rolling back, then drive down the other side in a low gear |
| 7 | Reverse bay parking | reverse between parked cars into the green bay (you get a grade for line, angle and centring) |
| 8 | Mock driving test | a full route from scratch, with traffic. You pass with 0 serious, 0 dangerous and ≤ 15 minor faults |
| 9 | Free drive | drive anywhere, with every rule checked. Press Esc to get a report |

Each lesson tells you what to do one step at a time and gives hints if you get stuck. The
step only moves on when you have actually done it. Route lessons show a **green arrow**
above the next junction and the route on the minimap. If you take a wrong turn, it
re-routes you.

### Faults the examiner marks

**Minor** (−3): stalling, gear crunch, harsh braking, coasting, over-revving, labouring the
engine, kerbing, poor lane position, no signal, wrong signal, indicator left on, turning
too fast, stopping over the line, driving with the handbrake on, reversing too fast, going
too fast in the car park, not following directions.
**Serious** (−10, fail): speeding, driving on the wrong side, rolling back, no seatbelt,
hitting a parked car.
**Dangerous** (−20, fail): running a red light, hitting a building or another vehicle.

At the end you get a report with your score, every fault, and a **coaching tip** for each one.

## 5. Connecting the STM32 rig

The simulator finds the STM32 by itself (USB vendor ids for the STM32 native USB, CH340,
CP210x and FTDI). The top-left of the screen shows `Controller: STM32 on COMx` when it is
connected. If the data stops for 0.5 s, it falls back to the keyboard.

### Serial protocol

USB CDC virtual COM port, 115200 baud, 8N1, one ASCII line about every 10 ms (100 Hz):

```
S,<steer>,<throttle>,<brake>,<clutch>,<gear>,<buttons>\n
```

| Field | Range | Meaning |
|---|---|---|
| steer | -1000 … 1000 | full left lock … full right lock, 0 = centre (calibrated on the MCU) |
| throttle, brake, clutch | 0 … 1000 | 0 = released, 1000 = floored (clutch 1000 = engine disconnected) |
| gear | -1, 0, 1…5, 9 | R, N, gears; **9 = no shifter fitted** (then the keyboard keys pick gears) |
| buttons | bitmask | bit0 ignition (momentary), bit1 left indicator (level), bit2 right indicator (level), bit3 horn (momentary), bit4 handbrake (level, 1 = on), bit5 aux/seatbelt (level) |

Example: `S,-125,430,0,1000,1,2`. Lines that don't start with `S,` are ignored, so use `#`
for debug text.

The handbrake, indicator and seatbelt bits are only used once the PC has seen them
switched on at least once. Until then, the keyboard keys still work for them, so you can
build the rig a piece at a time.

### Check the rig before driving

```
python tools/serial_monitor.py          (or: python tools/serial_monitor.py COM5)
```

It shows live bar graphs of every axis, the gear and the buttons, plus the sample rate.

### Settings (`sim/config.py`)

* `DRIVE_ON_LEFT = True`: keep left (Bangladesh, India, UK…). Set it to `False` for
  keep-right countries.
* `SERIAL_PORT = None`: auto-detect, or set it, e.g. `'COM5'`.
* `INVERT_STEER`, `PEDAL_DEADZONE`, `STEER_DEADZONE`: for wiring quirks.
* `KEYBOARD_CLUTCH_RELEASE_RATE`: make the keyboard clutch easier or harder.
* `BEGINNER_MODE`, `COACH`: what the two menu switches start as.
* `SHADOWS`: real-time shadows (set it to `False` on very slow PCs).
* `WINDOW_SIZE`, `FULLSCREEN`, `START_IN_COCKPIT_VIEW`, `ENGINE_SOUND`.

The car itself, including where the **biting point** is, gear ratios, brake strength and
mass, is set in `CarSpec` at the top of `sim/vehicle.py`.

## 6. STM32 firmware

> In this repository the final firmware is in `../firmware/` (STM32F746G-DISCO) and `../arduino_nano/`. The notes below describe the original design.


This is a sample Arduino-IDE (STM32duino) sketch for the **WeAct Black Pill STM32F411**.
It matches the hardware build guide's pin map:

| Pin | Connects to |
|---|---|
| PA1 | steering pot (10-turn 10 k) wiper |
| PA2 / PA3 / PA4 | throttle / brake / clutch pot wipers |
| PA5 / PA6 | joystick-module H-shifter X / Y |
| PB12 | ignition button, PB13 / PB14 left / right indicator, PB15 horn |
| PA8 | handbrake switch, PB10 aux / seatbelt switch (all switches to GND, internal pull-ups) |
| PB6 / PB7 | optional MPU6050 (SCL / SDA) |
| PC13 | on-board LED heartbeat |

All pots go between **3.3 V and GND**. Never put 5 V on an ADC pin.

To upload it:
1. Arduino IDE → *Preferences* → Additional board URLs:
   `https://github.com/stm32duino/BoardManagerFiles/raw/main/package_stmicroelectronics_index.json`
2. Boards Manager → install **STM32 MCU based boards**. Also install **STM32CubeProgrammer**
   from st.com, which is used for uploading.
3. Tools → Board: *Generic STM32F4 series*, Board part number: *BlackPill F411CE*,
   USB support: *CDC (generic 'Serial' supersede U(S)ART)*, Upload method:
   *STM32CubeProgrammer (DFU)*.
4. Hold **BOOT0**, tap **NRST**, let go of BOOT0, then click Upload.

**Calibration**: hold the ignition button while you plug in USB, sweep every axis to both
ends, release the pedals, centre the wheel, put the lever in neutral, then press ignition.
The values are saved to flash.

Options at the top of the sketch: `STEERING_USE_MPU6050 1` reads the steering angle from
an MPU6050 on the wheel (the accelerometer gives an absolute angle, smoothed by the gyro),
and `SHIFTER_FITTED 0` is for a rig without a gear lever.

## 7. Files

```
run.py                  start here
sim/app.py              window, camera, dashboard, menus, sound, input handling
sim/vehicle.py          engine / clutch / gearbox / brakes / steering physics
sim/session.py          one drive: rules, faults, scoring, route tracking
sim/lessons.py          the 9 lessons (add your own here)
sim/world.py            town map data, traffic lights, geometry
sim/traffic.py          AI cars
sim/scene.py            3D models of the town and cars
sim/gfx.py              procedural textures + mesh builder
sim/shading.py          sun / shadow / haze shader
sim/coach.py            the on-screen coach (what to do next)
sim/inputs.py           STM32 serial reader + keyboard pedals
sim/config.py           settings
tools/serial_monitor.py check the rig
(firmware is in ../firmware and ../arduino_nano)
```

## 8. Troubleshooting

* **"Controller: keyboard (STM32: no controller found)"**: run `tools/serial_monitor.py`.
  If it lists the port but auto-detect misses it, set `SERIAL_PORT` in `config.py`. Close
  the Arduino serial monitor first, because only one program can open the port.
* **Steering is reversed**: set `INVERT_STEER = True`. If the wheel is a bit off-centre,
  press **F5** while it is straight.
* **The car stalls every time**: let the clutch up more slowly through the biting point
  (the yellow mark on the C bar), or add a little gas.
* **Low frame rate**: set `SHADOWS = False`, use a smaller `WINDOW_SIZE`, or pick
  lessons without traffic.
* **Black or missing 3D**: you need OpenGL 3.2. Update the graphics driver.
* **No sound**: set `ENGINE_SOUND = False` if your audio device causes errors.
