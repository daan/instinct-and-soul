"""
recipes.py — instinct templates for the pebble tuner (StickS3 + Unit-Synth).

Inherited from kata_master's bring-up set, plus `restcheck`, which calibrates
the body's episode sense (lib/rest.py). Recipes carry no IV: tag, so they
land at once — the rest gate only holds back the spine's versioned rewrites.

Each entry: "args" — [(name, type, default)] filling {placeholders};
"code" — an async def run() coroutine. `{{...}}` survives as `{...}`.
"""

INSTINCT_IDLE = """
async def run():
    send("idle: pebble tuner")
    while True:
        await asyncio.sleep(5)
"""

RECIPES = {
    'synthcheck': {
        "args": [],
        "code": """
async def run():
    # No feedback line exists from the SAM2695, so this probes actively:
    # power the Grove 5V rail, then play three loud notes through each
    # candidate TX pin — the config that SOUNDS is the right wiring.
    # StickS3 Grove data pins are G9/G10 (see test/STICKS3); G2/G1 was the
    # old driver default and is probably wrong.
    try:
        M5.Power.setExtOutput(True)
        send("grove 5V rail: on")
    except Exception as e:
        send("grove 5V rail: {} (fine on USB power)".format(e))
    from machine import UART, Pin
    send("synthcheck: 3 notes per pin config — note which config SOUNDS")
    for tx, rx in ((9, 10), (10, 9), (2, 1), (1, 2)):
        try:
            u = UART(1, baudrate=31250, tx=Pin(tx), rx=Pin(rx))
        except Exception as e:
            send("tx=G{} rx=G{}: UART init failed: {}".format(tx, rx, e))
            continue
        send("tx=G{}: three notes NOW".format(tx))
        u.write(bytearray([0xB0, 7, 127]))        # ch0 volume max
        u.write(bytearray([0xC0, 11]))            # vibraphone
        for n in (60, 67, 72):
            u.write(bytearray([0x90, n, 120]))
            await asyncio.sleep_ms(350)
            u.write(bytearray([0x80, n, 0]))
        try:
            u.deinit()
        except Exception:
            pass
        await asyncio.sleep_ms(900)
    # this probe took UART 1 away from the runtime's Synth and left it on the
    # last pins tried: give it back, or everything after is silent (2026-12-04)
    try:
        Synth._uart = UART(1, baudrate=31250, tx=Pin(9), rx=Pin(10))
        send("synth restored on tx=G9")
    except Exception as e:
        send("synth NOT restored ({}): reset the board before playing".format(e))
    send("synthcheck done — set SYNTH_TX_PIN in lib/synth.py to the G-pin "
         "that sounded, reflash, and rerun a sound command")
    while True:
        await asyncio.sleep(1)
""",
    },
    'bendcheck': {
        "args": [],
        "code": """
async def run():
    # does pitch bend / vibrato reach the synth? the pad exactly as the seed
    # plays it, then five steps, each announced before it sounds.
    ch = 0
    Synth.all_off()
    Synth.program(ch, 89)
    Synth.control_change(ch, 7, 127)
    Synth.control_change(ch, 11, 110)
    Synth.control_change(ch, 1, 0)
    Synth.pitch_bend(ch, 0)
    Synth.note_on(ch, 69, 100)
    send("bendcheck 1/5: plain pad, 4s — the reference")
    await asyncio.sleep(4)
    send("bendcheck 2/5: bend full DOWN, default range (2 semitones), 4s")
    Synth.pitch_bend(ch, -8192)
    await asyncio.sleep(4)
    Synth.pitch_bend(ch, 0)
    send("bendcheck 3/5: back to plain, 3s")
    await asyncio.sleep(3)
    for cc, v in ((101, 0), (100, 0), (6, 12)):
        Synth.control_change(ch, cc, v)
    send("bendcheck 4/5: range set to an octave; slow slide DOWN an octave and back, 8s")
    for i in range(40):
        Synth.pitch_bend(ch, -int(8191 * i / 39))
        await asyncio.sleep_ms(100)
    for i in range(40):
        Synth.pitch_bend(ch, -int(8191 * (39 - i) / 39))
        await asyncio.sleep_ms(100)
    Synth.pitch_bend(ch, 0)
    send("bendcheck 5/5: vibrato (modulation 127), 4s")
    Synth.control_change(ch, 1, 127)
    await asyncio.sleep(4)
    Synth.control_change(ch, 1, 0)
    Synth.note_off(ch, 69)
    send("bendcheck done — which steps sounded different from step 1?")
    while True:
        await asyncio.sleep(1)
""",
    },
    'off': {
        "args": [],
        "code": """
async def run():
    Synth.all_off()
    send("synth silenced (all notes off)")
    while True:
        await asyncio.sleep(1)
""",
    },
    'vbat': {
        "args": [],
        "code": """
async def run():
    send("vbat: live battery while you play/charge")
    while True:
        send("vbat={}mV bat={}% charging={}".format(
            M5.Power.getBatteryVoltage(), M5.Power.getBatteryLevel(),
            M5.Power.isCharging()))
        await asyncio.sleep_ms(2000)
""",
    },
    'mastervol': {
        "args": [('v', int, 100)],
        "code": """
async def run():
    Synth.master_volume({v})
    send("master volume -> {v} (SysEx, scales all channels); test tone follows")
    Synth.program(2, 11)
    Synth.note(2, 69, 600, 95)
    while True:
        await asyncio.sleep(1)
""",
    },
    'note': {
        "args": [('ch', int, 0), ('note', int, 60), ('ms', int, 500), ('vel', int, 90)],
        "code": """
async def run():
    send("note ch={ch} note={note} ms={ms} vel={vel}")
    Synth.note({ch}, {note}, {ms}, {vel})
    await asyncio.sleep_ms({ms} + 100)
    send("note done")
    while True:
        await asyncio.sleep(1)
""",
    },
    'program': {
        "args": [('ch', int, 0), ('prog', int, 75)],
        "code": """
async def run():
    Synth.program({ch}, {prog})
    send("ch {ch} -> GM {prog}; test note")
    Synth.note({ch}, 69, 600, 95)
    while True:
        await asyncio.sleep(1)
""",
    },
    'imulog': {
        "args": [],
        "code": """
async def run():
    send("imulog: live accel + gyro. hold still, then move each axis...")
    WINDOW = 30
    ba = []
    bg = []
    while True:
        ax, ay, az = Imu.getAccel()
        gx, gy, gz = Imu.getGyro()
        ba.append((ax, ay, az))
        bg.append((gx, gy, gz))
        if len(ba) > WINDOW:
            ba.pop(0)
            bg.pop(0)
        if len(ba) == WINDOW:
            n = WINDOW
            ma = [sum(v[i] for v in ba) / n for i in range(3)]
            mg = [sum(v[i] for v in bg) / n for i in range(3)]
            send("accel=({:.3f},{:.3f},{:.3f}) gyro=({:.1f},{:.1f},{:.1f})".format(
                ma[0], ma[1], ma[2], mg[0], mg[1], mg[2]))
            ba.clear()
            bg.clear()
        await asyncio.sleep_ms(10)
""",
    },
    "restcheck": {
        "args": [],
        "code": """
async def run():
    # Calibrate lib/rest.py, the episode frame: leave it on the table, hold
    # it as still and level as you can, handle it gently, put it down. One
    # line per second. The failure that matters: REST while in a hand.
    import rest
    R = rest.FRAME
    send("restcheck: rest = tremor<{} slow<{}dps |a-1|<{}g flat<{}deg for {}s"
         " | handled = slow>{}dps or tremor>{}".format(
             rest.TREMOR_TABLE, rest.REST_DPS, rest.REST_G, rest.FLAT_DEG,
             rest.REST_HOLD_S, rest.HANDLED_DPS, rest.TREMOR_HAND))
    tlo, thi, alo, ahi, dev = 1e9, 0.0, 1e9, 0.0, 0.0
    t0 = time.ticks_ms()
    while True:
        a = Imu.getAccel()
        tlo, thi = min(tlo, R.tremor), max(thi, R.tremor)
        alo, ahi = min(alo, R.act or 0.0), max(ahi, R.act or 0.0)
        dev = max(dev, abs(math.sqrt(a[0]*a[0] + a[1]*a[1] + a[2]*a[2]) - 1.0))
        if time.ticks_diff(time.ticks_ms(), t0) >= 1000:
            f, off = rest.face_of(a)
            send("{} | tremor {:.2f}..{:.2f} | slow {:.2f}..{:.2f}dps | "
                 "|a-1| max {:.3f}g | {} off {:.0f}deg | episodes {}".format(
                     "REST   " if R.still else "HANDLED", tlo, thi, alo, ahi,
                     dev, f, off, R.episodes))
            tlo, thi, alo, ahi, dev = 1e9, 0.0, 1e9, 0.0, 0.0
            t0 = time.ticks_ms()
        await asyncio.sleep_ms(50)
""",
    },
}
