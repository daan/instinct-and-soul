# desk — a sit-stand desk with a will of its own

An M5Stack CoreS3 on the surface of a Linak (IKEA Idasen) sit-stand desk.
Character (set 2026-09-17): *a desk that loves to move, and loves it best
when its moving gives its person a day with a rhythm in it — sitting,
standing, sitting again.* It cannot make anyone stand. It can only be a
different height when they come back, and notice what they do about it.
The perch idea from MENAGERIE.md turned into furniture: awareness by
indirection, never a nag, at the timescale of days and weeks.

## The body

    Act      the BMI270, taken over from the M5 driver (400 Hz, ±2 g,
             drained through its FIFO by a pump in main.py): surface
             vibration is what typing and mousing look like from here.
             The pump publishes peak / RMS / quiet floor in milli-g,
             high-passed; what counts as busy stays in the seed. The
             instinct gets no Imu and no working M5.update() — the
             runtime owns the internal bus (see tools/README.md for why)
    Range    M5 Unit Ultrasonic IO (RCWL-9620, trigger/echo) on Grove
             Port B, pointed at where the person's body is. Rides on the
             desk, so the geometry is the same sitting or standing. Owned
             by a pump (the echo has to be caught exactly 41 ms after the
             trigger; lib/ultrasonic.py); the instinct reads mm()
    Pir      an M5 PIR unit on Grove Port A (signal G1), tilted 45° in
             the Lego fixture: motion, not presence. Polled and latched
             by a pump in main.py; the instinct reads high() / seen() /
             last_s() / per_min(). The seed does not use it yet
    Desk     the Linak DPG over BLE (lib/desk.py over lib/idasen.py) — or
             a VIRTUAL desk of the same shape until DESK_KIND is "ble" in
             main.py. height_mm(), moving(), commanded(), move_to(),
             stop(), result()
    Touch    the screen, latched by the runtime — the explicit channel
             (the CoreS3 has no physical BtnA)

The instinct's senses are those three — surface, beam, PIR — plus the
desk's own report and the tap. The display is the runtime's (no
`Widgets` in the instinct's scope).

**Ground truth is a second process on a second wire.** The creature
lives over WiFi (`spine creatures/desk`: journal, nightly reflection,
every instinct update). With `TRUTH_ROWS` on, main.py also prints one raw
row every 200 ms on USB serial — range, PIR, desk height and whose move,
vibration peak — which `python tools/ground_truth.py` stamps with the
host clock and lays beside a YOLO-labelled webcam, in office hours only.
Neither knows of the other; both use the host clock, so they join by
time. While it runs, the USB port is its own: stop it before `flash`.

**Their hand is not a separate sensor.** The desk reports its height
whether we moved it or they did; `Desk.commanded()` is the bit that tells
the two apart. Height changing with `commanded()` False is the paddle —
the person speaking. A paddle press also stops a move of ours (the frame
does that itself) and `result()` then reads `interrupted`.

**The body rule** (`MOVE_WHILE_PRESENT = False`, main.py): `move_to()` is
refused while Range reads someone within `SAFE_MM` (1 m), and a move in
progress is stopped the moment someone appears; both are journalled. A
desk rising into a lap is the one thing this creature must not be able
to do by accident. It is one policy line, flippable for the nudge
experiments the experience file sketches — knowingly.

## The mind

The seed (`seed_instinct.py`) writes what happened and does the one thing
a reflex can: it moves the desk to the *other* height while the person is
away, and watches what they do about it when they return.

    09:02 arrived — 14h away | desk 72cm (sitting) | range 61cm
    09:52 left — sat 50m at 72cm | active 41m of it
    09:55 moving the desk 72cm → 110cm — they sat 50m and have been
          away 3m (invite standing; move 1 of 4 today)
    09:56 I raised the desk 72cm → 110cm (arrived, 12s; my sense felt
          6.2mg of it)
    10:04 back after 12m — desk at 110cm (I put it there; was 72cm)
    10:14 they kept my height — standing at 110cm for 10m
    11:31 they moved the desk 110cm → 73cm while here, after standing 87m
    11:00 hour: present 52m (sit 0m, stand 52m), active 44m | desk 110cm
    22:00 day 2026-09-17 closed: present 7h10m over 6 visit(s), first
          09:02, last left 18:41 | sat 4h50m (longest 89m), stood 2h20m
          (longest 87m), active 5h30m | my moves 3: kept 2, undone 1, cut
          short 0 | their moves 4, stood up on their own 1 | taps 0 |
          heights learned: sit 72cm (5 holds), stand 110cm (3 holds)
    REFLECTION: day closed (day 3 of my life here) ...

Every move of ours is an invitation with an outcome — **kept** (they
worked at it for 10 min), **undone** (they moved it back within 5 min of
returning: a no, which buys quiet, doubling with each no in a row), or
**cut short**. Three nos in a row summon a reflection; otherwise the
creature thinks **once a day, at 22:00**, with the day's summary as the
reason. The spine runs all day on the host; `--resume` carries the
experience from night to night.

What it learns, starting day one: where THIS person sits and stands (the
mean of heights held ≥10 min, replacing the seed's 72/110 defaults once
two holds agree), their attendance (first arrival, last leaving, visits,
bout lengths — in every day line, for the soul to accumulate across days
in the experience), and which invitations this person answers. The
`seed_experience.md` marks every constant GUESSED and says what would
measure it; the ideas shelf there (the nudge, the half-way height, the
morning height, timing moves to a break that always happens) is where
the soul's first weeks are expected to go.

## Structure

    creatures/desk/
      main.py              the runtime (live, always on: journal replay,
                           IV/TIME handshake, mem, the range pump, the
                           desk task, the body rule, touch latch)
      lib/
        calc.py            Calc (Gate / Running / Ema / Ring / ...)
        bmi270.py          the IMU takeover + FIFO drain (pump only)
        ultrasonic.py      the RCWL-9620 trigger/echo driver (pump only)
        desk.py            BleDesk / VirtualDesk, one interface
        idasen.py          the Linak BLE protocol (aioble), verified on the
                           desk from a CoreS3 — the idasen-test port, verbatim
      seed_instinct.py     the mind
      character.md, embodiment.md, seed_experience.md, creature.toml
      tune.py, recipes.py  bring-up tools
      smoke_desk.py        the seed against a stubbed body, CPython,
                           a compressed day — run it after every seed edit
      tools/               bench code from ../idasen-test, not flashed:
                           the VERIFIED aioble desk driver + its touch UI,
                           and the BMI270 scope (see tools/README.md)
      condition_1/         THE BASELINE: the same body (symlinks) with the
                           simplest instinct that moves — two fixed heights
                           (850 / 1100), the other one a minute after the
                           person leaves, once per absence, after at least
                           five minutes of presence; no learning, no
                           reflection (see condition_1/README.md)
      condition_2/         ALWAYS STANDING WHEN AWAY (from 2026-10-05): the
                           policy that followed the baseline — up to 1100
                           a minute after every absence, never lowered by
                           the instinct; sitting is the person's own move
                           (see condition_2/README.md)
      logging/             THE CONDITION TO RUN FIRST: the same body
                           (symlinks) with an instinct that only writes —
                           no moves, no learning, no reflection. A day or
                           a week of it is where PRESENT_MM / ABSENT_MM /
                           ACT_MG get read off a real working pattern
                           (see logging/README.md)
      logs/                sessions (gitignored)

## Bring-up

    flash creatures/desk --wifi <profile>
    tune  creatures/desk

The box connects to ONE spine address, so the network has to keep the
host's address still. In the lab the host machine is the access point
itself (a NetworkManager hotspot on its WiFi card, the host always
10.42.0.1, its wired port carrying the internet): nothing else to power,
and no dependence on the building's WiFi. On a shared network, the
host's mDNS name (`<hostname>.local`) works as `spine_host` too — the
box resolves it.

1. `scan` — the boot log should say `range: ultrasonic IO unit on Port
   B ... first ping NNN mm (ok)` or `(far)`, the BOOT line `range=ok`,
   and `scan` shows readings with `ok` or `far`, never `no pulse`.
2. `range` — sit, lean back, reach into a drawer, stand, walk away, come
   back. The empty chair should read over a metre or `echo-`; a person
   a few hundred mm. Move the seed's `PRESENT_MM` / `ABSENT_MM` to fit.
3. `activity` — hands off, then type, then mouse. The boot log should
   say `act: BMI270 taken over` and the view should show ~400 Hz; the
   floor is hands-off on this surface. `ACT_MG` goes between the floor
   and typing with room on both sides. `imulog` streams the blocks as
   CSV for a longer look.
4. `desk` with the virtual desk, then `goto 110`, `hand 72` (the pretend
   paddle: a `DESK:<mm>` message, so the running instinct sees it as
   THEIR move and `goto` while sitting there gets refused by the body
   rule). Then `deploy baseline` and play a day through by hand.
5. The real desk: set `DESK_KIND = "ble"` and reflash. The runtime finds
   the desk by its advertised name ("Desk NNNN" — `blescan` shows it;
   `DESK_MAC` only pins one desk among several). **The first time, put
   the desk in pairing mode** (hold the Bluetooth button on the control
   box until its LED blinks): the desk only talks to bonded boards, and
   the bond then lives in `/flash/ble_secrets.json`. The serial log says
   `desk: connected <mac> at <mm>`. Then `desk` again: press the paddle
   and watch height change with `THEIRS`; `goto` from a distance and
   watch `MINE`.

Then, before the learning desk: `spine creatures/desk/logging
--max-reflections 0` for a day or a week, and set the seed's guessed
thresholds from what it wrote (logging/seed_experience.md says how).
Then `spine creatures/desk` for the first day, `spine creatures/desk
--resume` every day after.

    python creatures/desk/smoke_desk.py     # the seed's logic, no hardware

## First day of the full runtime on the desk (2026-09-30)

What the list below did not know yet, found with a spine attached:

- **The internal bus is lost to four calls, and re-opening it recovers
  it.** Measured one call at a time: `machine.RTC().datetime(<set>)`,
  `M5.Power.*`, `M5.Display.setBrightness()` and `M5.update()` each leave
  the runtime's `I2C(0)` handle dead (error 259 on every read); reading
  the clock, drawing labels, `Speaker.stop()`, Bluetooth and WiFi do not.
  The spine sends the time at every connect, so the IMU and touch died
  seconds after the first connection — and each failed read stalled the
  loop long enough that the range pump missed every echo from a person
  (it only ever saw "no echo"). main.py now re-opens the bus after the
  clock is set and after brightness changes, reads the supply voltages
  once at boot instead of per BOOT line, and the act pump re-opens it on
  its own after three failed reads (`_reopen_bus`).
- **The range pump inside the runtime** works with `READ_AT_MS = 20` (was
  33): read() is entered ~27 ms after the ping on average, about 5% of
  pings are still lost to a late wake, and the pump prints that figure
  once a minute (`range: 300 pings, N lost to a late wake ...`).
- **BleDesk, both sides**: with `DESK_KIND = "ble"` the runtime found
  the desk by name, connected on the existing bond and reports its
  height; on 2026-10-01 the first commanded move went through the
  adapter from the tuner (`goto 110`) and arrived. The body rule showed
  itself on the way: `goto` is refused while the beam reads someone
  within a metre, which it does for the person standing at the desk to
  test it — send it from outside the beam.
- **The PIR** (Port A) is a sense, and the raw rows on USB serial feed
  tools/ground_truth.py.

## Not yet verified on hardware (2026-09-17)

- **`lib/desk.py`'s BleDesk adapter** (2026-09-17). The protocol under
  it, `lib/idasen.py`, was driven against the desk from a CoreS3 in
  ../idasen-test (bonding, discovery by name, commanded moves, paddle
  interruption, manual moves — see tools/README.md) and is copied
  verbatim. What has NOT run on hardware is the adapter around it: the
  non-blocking move_to()/stop()/result() face, retargeting mid-move,
  the reconnect loop, and mm/s derived from height over time (the
  desk's own speed number is no clean unit, so only its sign is used).
  The adapter's logic runs against a stubbed driver on CPython; the
  first bench session confirms it on the desk.
- **The BMI270 takeover** (`lib/bmi270.py`, the pump in main.py). The
  register writes for rate and range, and the sample format, ran in
  imu_viz; the FIFO path (headerless accel-only frames, drained every
  50 ms) is from the datasheet and has not. The boot log prints the
  registers as read back; the `activity` view's Hz figure says whether
  frames flow. If the FIFO misbehaves, polling the data registers as
  imu_viz did is the fallback.
- **The internal bus beside the M5 driver.** imu_viz ran `machine.I2C(0)`
  on scl=11/sda=12 next to the M5 driver for an afternoon, with a few
  NACKs a minute and with `M5.update()` never called. The runtime does
  the same, and reads touch straight from the FT6336 at 0x38 — also
  from imu_viz. Port A moved to `SoftI2C` so the hardware controller is
  free for the internal bus.
- **The ultrasonic unit is the IO one, and it was never read before
  2026-09-23.** The unit on the desk is the trigger/echo variant: its
  ECHO line idles driven low, so the I2C probe of Port A that the runtime
  had until then "found 0x57" at every address and every read was zeros
  — `range=ok`, `no echo`, forever. tools/sense_viz.py established the
  unit's real behaviour on the board: ECHO rises a fixed 41.3 ms after
  the trigger, the width is the distance, and nothing in range is a fixed
  46.9 ms pulse (8 m), which the driver collapses to 0. The driver
  (lib/ultrasonic.py) times the pulse with a short blocking read placed
  just before the rise, because a pin interrupt on this firmware was up
  to 20 ms late beside a busy task; a late wake is recovered from the
  known rise time or dropped, never misread. Verified on the board under
  a synthetic load; the pump inside the full runtime has not run yet.
- **`ACT_MG`, `PRESENT_MM`, `ABSENT_MM`** — guessed; the tuner recipes
  above are how they get measured.
