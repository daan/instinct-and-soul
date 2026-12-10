"""
recipes.py — instinct templates for the desk tuner.

The body is a CoreS3 on the desk surface with an ultrasonic unit (the IO one) on Port B
and a Linak desk over BLE (or the virtual one). The tuner's jobs before the
first real day: see that the RANGE reads what a person at this desk reads
(and what the empty chair reads), find the ACTIVITY level typing produces
on this frame, and drive the DESK by hand to confirm the link and the body
rule.

Each entry maps a recipe name to a spec:
  "args" — list of (arg_name, type, default) tuples used to fill {placeholders}
  "code" — async def run() coroutine string to deploy on the board

Templates use Python str.format substitution: `{name}` is filled at dispatch
time, `{{...}}` survives as `{...}` for the runtime's own .format() calls.
Recipes with no args are sent verbatim, so single braces are fine there.
"""

INSTINCT_IDLE = """
async def run():
    send("idle: desk tuner — desk {} {} at {} | range {}".format(
        Desk.kind(), "linked" if Desk.connected() else "UNLINKED",
        Desk.height_mm(), Range.mm()))
    n = 0
    while True:
        n += 1
        if n % 100 == 0:
            h = Desk.height_mm()
            send("desk {} | range {} | {}".format(
                "?" if h is None else "{:.0f}mm".format(h), Range.mm(),
                "moving" if Desk.moving() else "still"))
        await asyncio.sleep_ms(50)
"""

RECIPES = {
    "scan": {
        "args": [],
        "code": """
async def run():
    # Is the ultrasonic unit answering on Port B? The runtime's pump owns
    # the pins (TRIG G9, ECHO G8), so this watches its readings rather
    # than pinging beside it: five seconds of mm / why / age. "far" is
    # the unit's own "nothing within 4.5 m"; "no pulse" is no unit.
    send("runtime says range {} (boot probe)".format("ok" if Range.ok() else "ABSENT"))
    for _ in range(25):
        mm = Range.mm()
        send("range {} | {} | age {}ms".format(
            "none" if mm is None else "{:.0f}mm".format(mm), Range.why(), Range.age_ms()))
        await asyncio.sleep_ms(200)
    while True:
        await asyncio.sleep(1)
""",
    },
    "range": {
        "args": [("present_mm", float, 850.0), ("absent_mm", float, 1100.0)],
        "code": """
async def run():
    # THE PRESENCE VIEW — the beam, raw, plus the seed's gate at
    # present<{present_mm} / absent>{absent_mm} so you see where the
    # edges fall. Sit, lean back, reach for a drawer, stand up, walk away,
    # come back. Watch that:
    #   (a) sitting and standing both read a few hundred mm
    #   (b) the empty chair reads over a metre, or 0 (no echo)
    #   (c) a lean-back stays inside the dead band, not past it
    # The gate uses the seed's holds (5 s arrive, 90 s leave), so an edge
    # arrives late on purpose.
    gate = Calc.Gate(-{absent_mm}, -{present_mm}, rise_hold_s=5.0, fall_hold_s=90.0)
    send("range view: present<{present_mm} absent>{absent_mm}")
    n = 0
    while True:
        now = time.ticks_ms() / 1000.0
        mm = Range.mm()
        if mm is None:
            send("no ultrasonic unit — check `scan`")
            await asyncio.sleep(5)
            continue
        edge = gate.update(-mm if mm > 0 else -{absent_mm} - 1, now)
        if edge is not None:
            send("=== {{}} after {{:.0f}}s ===".format(
                "ARRIVED" if edge[0] == "rise" else "LEFT", edge[2]))
        n += 1
        if n % 5 == 0:
            send("range {{:>5}} | {{}} | age {{}}ms".format(
                "echo-" if mm == 0 else "{{:.0f}}".format(mm),
                "present" if gate.state else "absent", Range.age_ms()))
        await asyncio.sleep_ms(200)
""",
    },
    "pir": {
        "args": [],
        "code": """
async def run():
    # THE MOTION VIEW — the PIR on Port A (G1), tilted 45 degrees, beside
    # the beam so the two can be compared. Walk past behind the chair, sit
    # down, sit still, type, stand, leave. Watch for: how far away it still
    # fires, how long it holds after you stop, and how soon sitting still
    # goes quiet on it while the beam still reads you.
    if not Pir.ok():
        send("motion view: NO PIR — PIR_PIN is None or the pin setup failed")
    send("motion view: walk past, sit, sit still, leave")
    n = 0
    while True:
        seen = Pir.seen()
        n += 1
        if seen or n % 5 == 0:
            mm = Range.mm()
            ls = Pir.last_s()
            send("pir {} | seen {} | last {} | {}/min | range {}".format(
                "HIGH" if Pir.high() else "low ", "1" if seen else "0",
                "never" if ls is None else "{:.1f}s ago".format(ls), Pir.per_min(),
                "none" if mm is None else ("echo-" if mm == 0 else "{:.0f}mm".format(mm))))
        await asyncio.sleep_ms(200)
""",
    },
    "activity": {
        "args": [],
        "code": """
async def run():
    # THE ACTIVITY VIEW — exactly the seed's sense: Act.peak_mg() (the
    # biggest tap in 0.3 s, high-passed) smoothed over 10 s, next to the
    # pump's own numbers. Hands off, then type, then mouse, then set a mug
    # down. ACT_MG should sit between "hands off" and "typing" with room
    # on both sides; the floor says what "hands off" is on THIS surface.
    if not Act.ok():
        send("activity view: NO IMU — the BMI270 takeover failed at boot")
    ema = Calc.Ema(10.0)
    biggest = 0.0
    n = 0
    send("activity view: hands off first, then type")
    while True:
        now = time.ticks_ms() / 1000.0
        pk = Act.peak_mg() or 0.0
        act = ema.update(pk, now)
        if pk > biggest:
            biggest = pk
        n += 1
        if n % 20 == 0:
            fl = Act.floor_mg()
            send("act {:5.2f}mg (10s) | peak {:5.1f}mg (0.3s) | biggest {:5.1f} | "
                 "rms {:4.2f} | floor {} | {}Hz".format(
                     act, pk, biggest, Act.rms_mg() or 0.0,
                     "?" if fl is None else "{:.2f}".format(fl), Act.rate_hz()))
            biggest = 0.0
        await asyncio.sleep_ms(50)
""",
    },
    "desk": {
        "args": [],
        "code": """
async def run():
    # THE DESK VIEW — height, speed, link, whose move. Press the paddle:
    # the height should change with commanded=False. `goto` from the
    # tuner: commanded=True until it arrives, then result() reports.
    send("desk view: {} — press the paddle, or `goto <cm>`".format(Desk.kind()))
    last = None
    while True:
        h = Desk.height_mm()
        r = Desk.result()
        if r is not None:
            send("=== move {} : {} -> {} in {:.1f}s ===".format(
                r[0], r[1], "?" if r[2] is None else "{:.0f}".format(r[2]), r[3]))
        line = "{} | {:+.0f}mm/s | {} | {}{}".format(
            "?" if h is None else "{:.0f}mm".format(h), Desk.speed_mms(),
            "linked" if Desk.connected() else "UNLINKED",
            "MINE -> {:.0f}".format(Desk.target_mm()) if Desk.commanded()
            else ("THEIRS" if Desk.moving() else "still"),
            "" if Range.mm() is None else " | range {}".format(Range.mm()))
        if line != last:
            send(line)
            last = line
        await asyncio.sleep_ms(250)
""",
    },
    "goto": {
        "args": [("mm", float, 720.0)],
        "code": """
async def run():
    # Drive the desk to {mm} mm, then watch. The body's rules apply: busy
    # (typing, or less than 5 s since), or outside the height limits, and
    # the runtime refuses and journals why.
    ok = Desk.move_to({mm})
    send("goto {mm}: {{}}".format("accepted" if ok else "REFUSED: " + str(Desk.refusal())))
    while True:
        r = Desk.result()
        if r is not None:
            send("=== move {{}} : {{:.0f}} -> {{:.0f}} in {{:.1f}}s ===".format(
                r[0], r[1] or 0, r[2] or 0, r[3]))
        h = Desk.height_mm()
        send("{{}} | {{}}".format(
            "?" if h is None else "{{:.0f}}mm".format(h),
            "moving" if Desk.moving() else "still"))
        await asyncio.sleep_ms(500)
""",
    },
    "busy": {
        "args": [],
        "code": """
async def run():
    # The body's hard rule, live: type, stop, watch it go quiet after ~5 s.
    # A move started while this says BUSY would be refused.
    was = None
    while True:
        b = Desk.busy()
        bp, be = Desk.busy_mg()
        send("{{:5}} | busy band {{:5.1f}} mg (smoothed {{:5.1f}}) | Act band {{:5.1f}} mg".format(
            "BUSY" if b else "quiet", bp, be, Act.peak_mg()))
        if b != was and was is not None:
            send("=== {{}} ===".format("busy" if b else "quiet: a move may start"))
        was = b
        await asyncio.sleep_ms(500)
""",
    },
    "stop": {
        "args": [],
        "code": """
async def run():
    Desk.stop()
    send("stop sent")
    while True:
        await asyncio.sleep(1)
""",
    },
    "touch": {
        "args": [],
        "code": """
async def run():
    # The explicit channel, end to end: every tap should land exactly once.
    send("touch test: tap the screen, slowly then fast")
    n = 0
    while True:
        if Touch.pressed():
            n += 1
            send("TAP #{} — last_s now {:.2f}".format(n, Touch.last_s()))
        await asyncio.sleep_ms(20)
""",
    },
    "tone": {
        "args": [("vol", int, 64)],
        "code": """
async def run():
    # A three-note figure at volume {vol}, every 5 s — the CoreS3 idiom:
    # one tone() call plays its whole duration by itself.
    send("tone at vol {vol} every 5s; `off` to stop")
    while True:
        Speaker.begin()
        Speaker.setVolume({vol})
        for f in (880, 1100, 1320):
            Speaker.tone(f, 120)
            await asyncio.sleep_ms(150)
        await asyncio.sleep_ms(5000)
""",
    },
    "blescan": {
        "args": [("secs", int, 10)],
        "code": """
async def run():
    # Find the desk's address: every advertiser seen in {secs} s, name and
    # MAC. A Linak DPG advertises as "Desk 1234" (no service UUID). The
    # runtime finds it by that name on its own; put the MAC into DESK_MAC
    # in main.py only to pin one desk among several.
    import aioble
    send("ble scan for {secs}s...")
    seen = {{}}
    async with aioble.scan(duration_ms={secs} * 1000, interval_us=30000,
                           window_us=30000, active=True) as scanner:
        async for r in scanner:
            mac = ":".join("{{:02X}}".format(b) for b in bytes(r.device.addr))
            name = r.name() or ""
            if mac not in seen or (name and not seen[mac]):
                seen[mac] = name
                send("  {{}}  {{}}  rssi {{}}".format(mac, name or "(no name)", r.rssi))
    send("scan done: {{}} devices".format(len(seen)))
    while True:
        await asyncio.sleep(1)
""",
    },
    "imulog": {
        "args": [],
        "code": """
async def run():
    # The pump's block figures, every block, as CSV — for capturing a
    # typing session to look at on the laptop. The raw samples never
    # leave the pump; this is the finest view there is.
    send("imulog: t_ms,peak_mg,rms_mg,floor_mg — one line per 50 ms block")
    last = None
    while True:
        t = Act.age_ms()
        if Act.ok() and t != last and t < 60:
            last = t
            fl = Act.floor_mg()
            send("{},{:.2f},{:.2f},{}".format(
                time.ticks_ms(), Act.peak_mg(), Act.rms_mg(),
                "" if fl is None else "{:.2f}".format(fl)))
        await asyncio.sleep_ms(25)
""",
    },
    "off": {
        "args": [],
        "code": """
async def run():
    try:
        Speaker.stop()
        Speaker.end()
    except Exception:
        pass
    Desk.stop()
    send("silenced, desk stopped")
    while True:
        await asyncio.sleep(1)
""",
    },
}
