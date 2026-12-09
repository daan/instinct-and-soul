# tools/ — bench code from the idasen-test experiments

Verbatim copies (paths in the docstrings adjusted) from
`../idasen-test` at commit 91a99fe (2026-09-16, plus the then-uncommitted
`imu_viz.py`). These are standalone scripts for the CoreS3: they are NOT
flashed by `flash creatures/desk` (only main.py, wifi.py and lib/ are) and
nothing in the runtime imports them. They are here because the two facts
they established on real hardware are what the creature's own drivers
have to be built on.

    desk_ui.py    the touch UI that exercised the desk driver (two presets,
                  SET, event line). Reconnects on its own. The driver
                  itself — the Linak/IKEA desk over BLE with aioble,
                  VERIFIED on the desk from a CoreS3: bonding, discovery
                  by name, commanded moves, handset interruption,
                  manual-move and obstacle-bounce detection — is
                  lib/idasen.py, verbatim; the runtime's BleDesk in
                  lib/desk.py is built on it.
    imu_viz.py    a live scope of the BMI270, read directly over I2C at
                  800 Hz / ±2 g, with a high-pass, per-10 ms peak/RMS, a
                  quiet-floor estimate and a threshold bar. This is how
                  "is typing visible from the desk surface?" was answered.
    sense_viz.py  the same idea for the presence sensors: the ultrasonic
                  unit on Grove Port B and a PIR unit on Port A (both of
                  its wires read, so the signal wire shows itself — the
                  port colours on the box did not match the notes in
                  test/CORES3/API.md). Since 2026-09-28 it runs in the
                  Lego fixture: screen rotated 180°, the PIR tilted 45°,
                  and, with a card in the slot, every ping logged to
                  /sd/sense_NNN.csv (range, why, PIR) from boot and the
                  same rows over USB serial; one-line commands come back
                  the other way (display on|off, log on|off, serial
                  on|off, present <mm>, status) — the port swap is the
                  fixture's too, and the runtime (lib/ultrasonic.py,
                  main.py) follows it. This
                  established (2026-09-23) that
                  the unit on the desk is the IO (trigger/echo) variant,
                  not the I2C one: its echo wire holds G1 low, so an I2C
                  scan "finds" every address and reads zeros, which is
                  what the runtime's old I2C driver had been seeing as
                  "found at 0x57, no echo" (lib/ultrasonic.py is now the
                  trigger/echo driver, timed here first). Distance and
                  PIR on one 64 s timeline, a PRESENT threshold bar moved
                  by touch, the PIR's hold time and rises per minute —
                  for aiming the beam and placing the PIR by walking about.

    sd_probe.py   which SPI slot lets the SD card share the bus with the
                  screen: mount, draw, count. Found (2026-09-28) that
                  machine.SDCard slot=2 re-muxes SCK 36 / MISO 35 / MOSI 37
                  away from the display (dark screen until a hard reset)
                  and slot=3 — the screen's own controller — shares.
                  Run from a clean hard reset, never after a mount.
    ground_truth.py  HOST side (CPython, `uv sync --extra groundtruth`), a
                  Textual dashboard that talks to the box over the USB
                  SERIAL cable and nothing else — no network, no spine.
                  It reads the runtime's raw `GT,...` rows (range, PIR,
                  desk height and whose move, vibration) and stamps them
                  with the wall clock (sense.csv); labels a webcam once a
                  second with YOLO (labels.csv): every box is FAR (shorter
                  than --min-h: the other end of the lab, counted but never
                  a trigger), NEAR, or AT THE DESK (at least --min-w wide,
                  the camera faces the chair from the desk), and the frame's
                  state is none / near / desk. Frames go to disk only as
                  CLIPS around a trigger — the camera's state changing,
                  the beam crossing the presence line, a PIR rise after
                  quiet, the table starting to move — --clip-s seconds
                  before and after, each with a contact sheet. When a
                  clip closes each trigger is judged against the other
                  side (did the camera see what the beam claimed, and the
                  reverse; was anyone at the desk during a move) and
                  events.csv gets a row per trigger with the verdict; the
                  DISAGREE rows are the ones to watch.
                  THE DAY, left to right over the office hours: the desk's
                  height as a graph, ▲▼ where the table was moved and by
                  whom, three presence rows under it — camera (the
                  truth), range, PIR — and a clips row. One directory per day under
                  logs/gt/, appended to and reloaded into the graph across
                  restarts. Records only in office hours (--hours 8-17);
                  /rec on|off overrides. The box's own WiFi/spine chatter
                  on the cable goes to serial.log, not the screen
                  (--verbose shows it). --headless for nohup; --bench when
                  the box runs sense_viz.py instead of the runtime.

## Running them

    pip install mpremote
    mpremote connect /dev/ttyACM0 resume mip install --target /flash/libs aioble
    mpremote connect /dev/ttyACM0 resume cp lib/idasen.py :/flash/libs/idasen.py
    mpremote connect /dev/ttyACM0 resume run tools/desk_ui.py
    mpremote connect /dev/ttyACM0 resume run tools/imu_viz.py
    mpremote connect /dev/ttyACM0 resume run tools/sense_viz.py

`resume` skips the soft reset that would restart the UIFlow2 launcher.
After `flash creatures/desk` the driver is already on the board as
`/lib/idasen.py`, so the `cp` line is only needed on a bare board.

## What the hardware taught (from the idasen-test README)

- **The desk only accepts connections from bonded devices.** First time:
  put the desk in pairing mode (hold the Bluetooth button on the control
  box until its LED blinks). The desk initiates pairing itself; the bond
  lands in `/flash/ble_secrets.json` and is reused afterwards.
- **The desk advertises no service UUID**, only the name `Desk NNNN` in
  its scan response, and uses a random address (type 1). Discovery must
  match on the name.
- **The reference input needs arming**: wakeup + stop on the command
  characteristic before the first reference-input write, refreshed every
  100 ms while moving; stop is a command STOP plus `01 80` on the
  reference input.
- **The M5 driver leaves the BMI270 at 100 Hz / ±8 g**, which hides
  key-tap transients. 800 Hz / ±2 g with a ~0.3 s high-pass shows typing
  as ~10 mg peaks over a sub-mg floor.
- **`M5.update()` must not run while `machine.I2C` owns the internal
  bus** (scl=11, sda=12): imu_viz reads touch straight from the FT6336
  at 0x38 instead.

Tested on a CoreS3 with UIFlow2 2.5.3 (MicroPython 1.27), aioble from mip.
