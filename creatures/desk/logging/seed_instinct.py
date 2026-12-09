async def run():
    # DESK, the LOGGING condition — the body reports, I write it down.
    #
    # I do not move the desk. I do not learn. I do not think: reflect() is
    # never called here, so the soul never runs and nothing I write is ever
    # read by anyone but the person looking at the log afterwards. This
    # instinct exists to answer one question before the learning desk is
    # let loose: what does a working day look like from this surface —
    # when does someone come and go, how often and how far do they move
    # the desk by hand, and what does the vibration sense read while they
    # type, mouse, and sit still? The thresholds the learning seed guesses
    # (PRESENT_MM / ABSENT_MM / ACT_MG) get set from these lines.
    #
    # Three kinds of line, all stamped with the clock:
    #   EVENTS   every edge as it happens: arrived / left, working / idle,
    #            every settled height change and whose hand it was, taps,
    #            the desk link coming and going
    #   MINUTES  one line per minute while anyone is here (every 10 min
    #            when not): presence and working as fractions, range
    #            spread, height, the vibration peak's max and mean, the
    #            quiet floor, and a five-bin histogram of the 0.3 s peak
    #            (<1 / 1-3 / 3-10 / 10-30 / >30 mg) — the histogram is
    #            where the threshold gets read off
    #   ROLL-UPS an hour line and a day line at DAY_CLOSE_HOUR
    #
    # Nothing here is a judgment except the two gates, and those exist so
    # the edges have somewhere to be; their constants are the learning
    # seed's guesses, written into every minute line as "busy%" so a wrong
    # guess is visible against the histogram rather than hidden.

    # ── the guesses under test (same values as the learning seed) ─────────
    PRESENT_MM = 850.0
    ABSENT_MM = 1100.0
    ARRIVE_HOLD_S = 5.0
    LEAVE_HOLD_S = 90.0
    ACT_MG = 5.0             # smoothed peak above this: "working"
    ACT_TAU_S = 10.0
    WORK_RISE_S = 5.0        # working after this long above
    WORK_FALL_S = 120.0      # idle after this long below — a pause to
                             # read is not a stop
    STAND_ABOVE_MM = 950.0   # a fixed line, only to label heights
    DAY_CLOSE_HOUR = 22

    MINUTE_S = 60.0
    QUIET_EVERY_S = 600.0    # minute lines this far apart when nobody is here
    HOUR_S = 3600.0
    DESK_STEP_MM = 8.0
    DESK_SETTLE_S = 2.0
    BINS = (1.0, 3.0, 10.0, 30.0)     # mg edges → 5 bins

    # ── helpers ───────────────────────────────────────────────────────────
    def clock_ok():
        return time.localtime()[0] >= 2020

    def clock():
        t = time.localtime()
        if t[0] >= 2020:
            return "{:02d}:{:02d}".format(t[3], t[4])
        return "t+{:.0f}m".format(time.ticks_ms() // 60000)

    def note(msg):
        send("{} {}".format(clock(), msg))

    def cm(mm):
        return "?" if mm is None else "{:.0f}cm".format(mm / 10.0)

    def mins(s):
        return "{:.0f}m".format(s / 60.0)

    def pct(part, whole):
        return "{:.0f}%".format(100.0 * part / whole) if whole else "-"

    def mono():
        t = time.ticks_ms()
        c = mem["clk"]
        c[0] += time.ticks_diff(t, c[1]) / 1000.0
        c[1] = t
        return c[0]

    def label(mm):
        if mm is None:
            return "?"
        return "standing" if mm >= STAND_ABOVE_MM else "sitting"

    def hist_str(h):
        return "<1:{} 1-3:{} 3-10:{} 10-30:{} >30:{}".format(*h)

    def bin_of(pk):
        for i, edge in enumerate(BINS):
            if pk < edge:
                return i
        return len(BINS)

    def fresh_acc():
        # seconds are accumulated from real dt, so a stalled loop or a
        # clock jump cannot inflate a total; the histogram is loop counts
        return {"n": 0, "span": 0.0, "present": 0.0, "busy": 0.0, "working": 0.0,
                "pk_max": 0.0, "pk_sum": 0.0, "hist": [0] * (len(BINS) + 1),
                "floor_min": None, "r_min": None, "r_max": None,
                "echo": 0, "rate": 0, "their_moves": 0, "taps": 0,
                "link_lost": 0}

    def fold(acc, dt, pk, present, busy, working, mm, floor):
        acc["n"] += 1
        acc["span"] += dt
        acc["present"] += dt if present else 0.0
        acc["busy"] += dt if busy else 0.0
        acc["working"] += dt if working else 0.0
        if pk is not None:
            if pk > acc["pk_max"]:
                acc["pk_max"] = pk
            acc["pk_sum"] += pk
            acc["hist"][bin_of(pk)] += 1
        if floor is not None and (acc["floor_min"] is None or floor < acc["floor_min"]):
            acc["floor_min"] = floor
        if mm is not None and mm > 0:
            acc["echo"] += 1
            if acc["r_min"] is None or mm < acc["r_min"]:
                acc["r_min"] = mm
            if acc["r_max"] is None or mm > acc["r_max"]:
                acc["r_max"] = mm

    def range_str(acc):
        if acc["r_min"] is None:
            return "no echo"
        return "{:.0f}-{:.0f}cm (echo {})".format(acc["r_min"] / 10.0, acc["r_max"] / 10.0,
                                                    pct(acc["echo"], acc["n"]))

    # ── what survives my rewrites ─────────────────────────────────────────
    mem.setdefault("clk", [0.0, time.ticks_ms()])
    mem.setdefault("restarts", 0)
    gate = mem.setdefault("gate", Calc.Gate(-ABSENT_MM, -PRESENT_MM,
                                            rise_hold_s=ARRIVE_HOLD_S,
                                            fall_hold_s=LEAVE_HOLD_S))
    work = mem.setdefault("work", Calc.Gate(ACT_MG * 0.6, ACT_MG,
                                            rise_hold_s=WORK_RISE_S,
                                            fall_hold_s=WORK_FALL_S))
    mem.setdefault("act_ema", Calc.Ema(ACT_TAU_S))
    mem.setdefault("settled_mm", None)
    mem.setdefault("left_at", None)
    mem.setdefault("minute", fresh_acc())
    mem.setdefault("hour", fresh_acc())
    day = mem.setdefault("day", fresh_acc())
    day.setdefault("date", None)
    day.setdefault("closed", False)
    day.setdefault("visits", 0)
    day.setdefault("first_arrival", None)
    day.setdefault("last_leave", None)
    day.setdefault("longest_present", 0.0)
    day.setdefault("longest_working", 0.0)
    mem.setdefault("t_minute", None)
    mem.setdefault("t_hour", None)

    now = mono()
    if mem["restarts"] == 0:
        note("awake (logging condition: I write, I never move, I never think) — "
             "desk {} {} | range {} | act {}".format(
                 Desk.kind(), cm(Desk.height_mm()), cm(Range.mm()),
                 "{}Hz".format(Act.rate_hz()) if Act.ok() else "ABSENT"))
        mem["restarts"] = 1
    else:
        mem["restarts"] += 1
        note("awake again (restart #{}) — counters kept".format(mem["restarts"]))
    if mem["t_minute"] is None:
        mem["t_minute"] = now
    if mem["t_hour"] is None:
        mem["t_hour"] = now

    last_h = Desk.height_mm()
    last_t = now
    h_changed_at = now
    move_from = None
    move_started = now
    was_linked = Desk.connected()
    while True:
        now = mono()
        dt = now - last_t
        last_t = now
        if dt < 0 or dt > 5.0:          # a stall or a clock jump is not time spent
            dt = 0.0

        # ── the senses, this instant ──────────────────────────────────────
        pk = Act.peak_mg()
        act = mem["act_ema"].update(pk if pk is not None else 0.0, now)
        busy = act > ACT_MG
        floor = Act.floor_mg()
        mm = Range.mm()
        h = Desk.height_mm()

        # ── presence edges ────────────────────────────────────────────────
        edge = None
        if mm is not None:
            closeness = -mm if mm > 0 else -ABSENT_MM - 1.0
            edge = gate.update(closeness, now)
        present = bool(gate.state)
        if edge is not None and edge[0] == "rise":
            day["visits"] += 1
            away = "" if mem["left_at"] is None else " — {} away".format(mins(now - mem["left_at"]))
            if day["first_arrival"] is None:
                day["first_arrival"] = clock()
            note("arrived{} | range {} | desk {} ({})".format(away, cm(mm), cm(h), label(h)))
        elif edge is not None and edge[0] == "fall":
            stay = edge[2]
            mem["left_at"] = now
            day["last_leave"] = clock()
            if stay > day["longest_present"]:
                day["longest_present"] = stay
            note("left — after {} here | range {} | desk {} ({})".format(
                mins(stay), "no echo" if not mm else cm(mm), cm(h), label(h)))

        # ── working edges ─────────────────────────────────────────────────
        wedge = work.update(act, now)
        working = bool(work.state)
        if wedge is not None and wedge[0] == "rise":
            note("working — act {:.1f}mg (peak {:.1f}, floor {}) | {}".format(
                act, pk if pk is not None else 0.0,
                "?" if floor is None else "{:.2f}".format(floor),
                "present" if present else "NOBODY in the beam"))
        elif wedge is not None and wedge[0] == "fall":
            if wedge[2] > day["longest_working"]:
                day["longest_working"] = wedge[2]
            note("idle — after {} working | act {:.1f}mg".format(mins(wedge[2]), act))

        # ── the desk: every settled change of height, whose hand ──────────
        if h is not None:
            if last_h is None or abs(h - last_h) >= DESK_STEP_MM:
                if move_from is None and mem["settled_mm"] is not None:
                    move_from = mem["settled_mm"]
                    move_started = now
                h_changed_at = now
                last_h = h
            settled = now - h_changed_at >= DESK_SETTLE_S and not Desk.moving()
            if settled and mem["settled_mm"] is None:
                mem["settled_mm"] = h
                note("desk at {} ({})".format(cm(h), label(h)))
            elif settled and move_from is not None:
                whose = "MY hand?!" if Desk.commanded() or Desk.result() is not None else "their hand"
                note("desk {} → {} — {} ({:.0f}s, {}, {})".format(
                    cm(move_from), cm(h), whose, now - move_started,
                    "present" if present else "nobody here", label(h)))
                mem["minute"]["their_moves"] += 1
                mem["hour"]["their_moves"] += 1
                day["their_moves"] += 1
                mem["settled_mm"] = h
                move_from = None
        linked = Desk.connected()
        if linked != was_linked:
            note("desk link {}".format("back" if linked else "LOST"))
            if not linked:
                mem["hour"]["link_lost"] += 1
                day["link_lost"] += 1
            was_linked = linked

        # ── taps ──────────────────────────────────────────────────────────
        if Touch.pressed():
            note("tap on my screen")
            mem["minute"]["taps"] += 1
            mem["hour"]["taps"] += 1
            day["taps"] += 1

        # ── accumulate ────────────────────────────────────────────────────
        for acc in (mem["minute"], mem["hour"], day):
            fold(acc, dt, pk, present, busy, working, mm, floor)

        # ── the minute ────────────────────────────────────────────────────
        m = mem["minute"]
        due = MINUTE_S if (present or working or m["their_moves"] or m["taps"]) else QUIET_EVERY_S
        if now - mem["t_minute"] >= due:
            span = now - mem["t_minute"]
            note("min({}) | present {} | working {} busy {} | range {} | desk {} | "
                 "peak max {:.1f} mean {:.2f} | floor {} | {} | {}Hz".format(
                     mins(span), pct(m["present"], m["span"]), pct(m["working"], m["span"]),
                     pct(m["busy"], m["span"]), range_str(m), cm(h),
                     m["pk_max"], m["pk_sum"] / m["n"] if m["n"] else 0.0,
                     "?" if m["floor_min"] is None else "{:.2f}".format(m["floor_min"]),
                     hist_str(m["hist"]), Act.rate_hz()))
            mem["minute"] = fresh_acc()
            mem["t_minute"] = now

        # ── the hour ──────────────────────────────────────────────────────
        if now - mem["t_hour"] >= HOUR_S:
            a = mem["hour"]
            note("hour | present {} | working {} | their moves {} | taps {} | "
                 "range {} | peak max {:.1f} mean {:.2f} | floor {} | {} | "
                 "link lost {}x".format(
                     mins(a["present"]), mins(a["working"]),
                     a["their_moves"], a["taps"], range_str(a), a["pk_max"],
                     a["pk_sum"] / a["n"] if a["n"] else 0.0,
                     "?" if a["floor_min"] is None else "{:.2f}".format(a["floor_min"]),
                     hist_str(a["hist"]), a["link_lost"]))
            mem["hour"] = fresh_acc()
            mem["t_hour"] = now

        # ── the day ───────────────────────────────────────────────────────
        if clock_ok():
            t = time.localtime()
            today = "{:04d}-{:02d}-{:02d}".format(t[0], t[1], t[2])
            if day["date"] != today:
                day["date"], day["closed"] = today, False
            if t[3] >= DAY_CLOSE_HOUR and not day["closed"]:
                day["closed"] = True
                note("day {} closed | present {} over {} visit(s) (longest {}), "
                     "first {}, last left {} | working {} (longest {}) | their "
                     "moves {} | taps {} | range {} | peak max {:.1f} mean {:.2f} | "
                     "floor {} | {} | link lost {}x — no reflection: this "
                     "instinct only writes".format(
                         day["date"], mins(day["present"]),
                         day["visits"], mins(day["longest_present"]),
                         day["first_arrival"], day["last_leave"],
                         mins(day["working"]),
                         mins(day["longest_working"]), day["their_moves"],
                         day["taps"], range_str(day), day["pk_max"],
                         day["pk_sum"] / day["n"] if day["n"] else 0.0,
                         "?" if day["floor_min"] is None else "{:.2f}".format(day["floor_min"]),
                         hist_str(day["hist"]), day["link_lost"]))
                keep = day["date"]
                day.clear()
                day.update(fresh_acc())
                day.update({"date": keep, "closed": True, "visits": 0,
                            "first_arrival": None, "last_leave": None,
                            "longest_present": 0.0, "longest_working": 0.0})

        await asyncio.sleep_ms(50)
