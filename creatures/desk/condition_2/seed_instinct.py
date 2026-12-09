async def run():
    # DESK, CONDITION 2 — always standing when they are away.
    #
    # Condition 1 answered every absence with the OTHER height. This one has
    # a single answer: whenever they have been gone for LEAVE_HOLD_S — the
    # beam reads nobody and the PIR has been quiet that long — the desk goes
    # to the STANDING height, if it is not there already. So they always
    # come back to a desk that asks them to stand, and sitting is something
    # they choose with their own hand, every time. I never lower the desk.
    # I do not learn, I do not adapt, I do not think: reflect() is never
    # called here. I write down what I did and what they did about it, in
    # the learning desk's words: how long they stood at my height before
    # lowering it is the whole measure of this condition.
    #
    # The body keeps the rules that matter: it refuses a move while the
    # beam reads someone within a metre, and stops one the moment someone
    # appears. A press of the paddle stops a move too. My own rule is only
    # that I never start one while the PIR has fired in the last minute.
    #
    # The lines (all stamped with the clock):
    #   EVENTS   arrived / left, working / idle, every settled height change
    #            and whose hand, my moves and how they ended, what they did
    #            about my height (kept / undone), taps, the desk link
    #   MINUTES  one line per minute while anyone is here (every 10 min when
    #            not): presence and working as fractions, range spread, PIR
    #            high fraction and rises, height, the vibration peak's max
    #            and mean, the quiet floor, the five-bin histogram
    #   ROLL-UPS an hour line and a day line at DAY_CLOSE_HOUR

    # ── the two heights, theirs (2026-09-30) ──────────────────────────────
    SIT_MM = 850.0
    STAND_MM = 1100.0

    # ── when I move ───────────────────────────────────────────────────────
    PRESENT_MIN_S = 0.0      # ALWAYS: any absence is answered, however short
                             # the visit before it (condition 1 asked for five
                             # minutes; raise this to bring that guard back)
    AT_HEIGHT_MM = 30.0      # this near the standing height counts as there
    LEAVE_HOLD_S = 60.0      # nobody in the beam this long = they left; I
                             # move at that moment (so: one minute after)
    PIR_QUIET_S = 60.0       # ...and the PIR has not fired for this long
    RETRY_REFUSED_S = 30.0   # the body refused (someone too near): not before
    TAP_QUIET_S = 3600.0     # a tap on my screen: leave it, for an hour

    # ── the senses' guesses (the learning seed's) ─────────────────────────
    PRESENT_MM = 850.0       # nearer than this: someone is at the desk
    ABSENT_MM = 1100.0       # farther than this (or no echo): nobody
    ARRIVE_HOLD_S = 5.0      # a passer-by is not an arrival
    ACT_MG = 8.0             # smoothed peak above this: "working" begins
    WORK_LOW_MG = 7.0        # ...and below this it ends. MEASURED 2026-10-01
                             # to 10-05 against the camera, on the 10 s
                             # smoothed peak this gate actually reads: an
                             # empty desk sits at 6.1 mg (99th pct 6.6); with
                             # the person there it is above 7 mg 85% of the
                             # time, median 9.9. The earlier edges (5, then
                             # 9 with a lower edge at 0.6 x) had the lower
                             # edge UNDER the sensor's own noise, so
                             # "working" once begun never ended
    ACT_TAU_S = 10.0
    WORK_RISE_S = 5.0
    WORK_FALL_S = 120.0
    KEPT_S = 600.0           # they were PRESENT at my height this long: kept
                             # (counted across visits, not by the clock)
    REVERSAL_S = 300.0       # they undid my height within this of returning: a no

    # ── the record ────────────────────────────────────────────────────────
    DAY_CLOSE_HOUR = 22
    MINUTE_S = 60.0
    QUIET_EVERY_S = 600.0
    HOUR_S = 3600.0
    DESK_STEP_MM = 8.0
    DESK_SETTLE_S = 2.0
    BINS = (1.0, 3.0, 10.0, 30.0)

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
        return "standing" if mm >= (SIT_MM + STAND_MM) / 2 else "sitting"

    def hist_str(h):
        return "<1:{} 1-3:{} 3-10:{} 10-30:{} >30:{}".format(*h)

    def bin_of(pk):
        for i, edge in enumerate(BINS):
            if pk < edge:
                return i
        return len(BINS)

    def fresh_acc():
        return {"n": 0, "span": 0.0, "present": 0.0, "busy": 0.0, "working": 0.0,
                "pir": 0.0, "rises": 0,
                "pk_max": 0.0, "pk_sum": 0.0, "hist": [0] * (len(BINS) + 1),
                "floor_min": None, "r_min": None, "r_max": None,
                "echo": 0, "their_moves": 0, "my_moves": 0, "kept": 0, "undone": 0,
                "cut": 0, "taps": 0, "link_lost": 0}

    def fold(acc, dt, pk, present, busy, working, mm, floor, pir_hi):
        acc["n"] += 1
        acc["span"] += dt
        acc["present"] += dt if present else 0.0
        acc["busy"] += dt if busy else 0.0
        acc["working"] += dt if working else 0.0
        acc["pir"] += dt if pir_hi else 0.0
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

    def bump(key, n=1):
        for acc in (mem["minute"], mem["hour"], day):
            acc[key] += n

    def moves_str(acc):
        return "my moves {}: kept {}, undone {}, cut short {} | their moves {}".format(
            acc["my_moves"], acc["kept"], acc["undone"], acc["cut"], acc["their_moves"])

    # ── what survives my rewrites ─────────────────────────────────────────
    mem.setdefault("clk", [0.0, time.ticks_ms()])
    mem.setdefault("restarts", 0)
    gate = mem.setdefault("gate", Calc.Gate(-ABSENT_MM, -PRESENT_MM,
                                            rise_hold_s=ARRIVE_HOLD_S,
                                            fall_hold_s=LEAVE_HOLD_S))
    gate.low, gate.high = -ABSENT_MM, -PRESENT_MM           # setdefault hands
    gate.rise_hold, gate.fall_hold = ARRIVE_HOLD_S, LEAVE_HOLD_S   # back the OLD gate
    work = mem.setdefault("work", Calc.Gate(WORK_LOW_MG, ACT_MG,
                                            rise_hold_s=WORK_RISE_S,
                                            fall_hold_s=WORK_FALL_S))
    work.low, work.high = WORK_LOW_MG, ACT_MG               # the OLD gate comes back
    work.rise_hold, work.fall_hold = WORK_RISE_S, WORK_FALL_S   # with its old edges
    mem.setdefault("act_ema", Calc.Ema(ACT_TAU_S))
    mem.setdefault("settled_mm", None)
    mem.setdefault("left_at", None)
    mem.setdefault("stay", 0.0)             # how long the last visit lasted
    mem.setdefault("can_move", False)       # one move per absence
    mem.setdefault("pending", None)         # my open act: {t, from, to, returned}
    mem.setdefault("resume_to", None)       # a move of mine that was stopped short:
                                            # finish it once the way is clear
    mem.setdefault("resume_from", None)     # ...and remember where it began
    mem.setdefault("quiet_until", 0.0)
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
        note("awake (condition 2: sitting {} is theirs, standing {} is mine — up a minute "
             "after they leave, every time) — desk {} {} | range {} | pir {} | act {}".format(
                 cm(SIT_MM), cm(STAND_MM), Desk.kind(), cm(Desk.height_mm()), cm(Range.mm()),
                 "ok" if Pir.ok() else "ABSENT",
                 "{}Hz".format(Act.rate_hz()) if Act.ok() else "ABSENT"))
        mem["restarts"] = 1
        if Desk.kind() == "virtual":
            note("(my desk is a pretend one — it travels, but nothing in the room does)")
    else:
        mem["restarts"] += 1
        note("awake again (restart #{}) — counters kept, {} today".format(
            mem["restarts"], moves_str(day)))
    if mem["t_minute"] is None:
        mem["t_minute"] = now
    if mem["t_hour"] is None:
        mem["t_hour"] = now

    last_h = Desk.height_mm()
    last_t = now
    h_changed_at = now
    move_from = None
    move_mine = False
    move_started = now
    act_peak = 0.0
    retry_after = 0.0
    was_linked = Desk.connected()
    while True:
        now = mono()
        dt = now - last_t
        last_t = now
        if dt < 0 or dt > 5.0:
            dt = 0.0

        # ── the senses, this instant ──────────────────────────────────────
        pk = Act.peak_mg()
        act = mem["act_ema"].update(pk if pk is not None else 0.0, now)
        busy = act > ACT_MG
        floor = Act.floor_mg()
        mm = Range.mm()
        h = Desk.height_mm()
        pir_hi = bool(Pir.high())
        pir_last = Pir.last_s()
        pir_quiet = pir_last is None or pir_last >= PIR_QUIET_S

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
            mem["can_move"] = False
            mem["resume_to"] = None          # they are here: whatever I was finishing is moot
            p = mem["pending"]
            if p is not None and p["returned"] is not None:
                p["returned"] = now           # back again: the no-window restarts
            if p is not None and p["returned"] is None:
                p["returned"] = now
                p.setdefault("held", 0.0)
                note("back{} — desk at {} (I put it there; was {}) | range {}".format(
                    away, cm(h), cm(p["from"]), cm(mm)))
            else:
                note("arrived{} | range {} | desk {} ({})".format(away, cm(mm), cm(h), label(h)))
        elif edge is not None and edge[0] == "fall":
            stay = edge[2]
            mem["left_at"] = edge[1]        # when the beam last read them, not when I was sure
            mem["stay"] = stay
            # An invitation is answered or not by the time they leave again. Left
            # open it would block every later move: on 2026-10-05 one from the
            # condition before sat open through a two-hour absence and the desk
            # never rose.
            p = mem["pending"]
            if p is not None and p["returned"] is not None:
                same = h is not None and abs(h - p["to"]) < 30.0
                note("...they left again after {} at my height{} — neither kept nor "
                     "undone; that invitation is closed".format(
                         mins(p.get("held", 0.0)), "" if same else " (and changed it)"))
                mem["pending"] = None
            mem["can_move"] = stay >= PRESENT_MIN_S
            day["last_leave"] = clock()
            if stay > day["longest_present"]:
                day["longest_present"] = stay
            note("left — after {} here | range {} | desk {} ({}){}".format(
                mins(stay), "no echo" if not mm else cm(mm), cm(h), label(h),
                " — too short a visit to answer" if not mem["can_move"] else
                " — already standing, nothing for me to do"
                if h is not None and abs(STAND_MM - h) < AT_HEIGHT_MM else ""))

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

        # ── my open act resolves as KEPT once they have been at it long enough ──
        p = mem["pending"]
        if p is not None and p["returned"] is not None and present:
            p["held"] = p.get("held", 0.0) + dt
            if p["held"] >= KEPT_S:
                note("they kept my height — {} at {} for {}".format(
                    label(h), cm(h), mins(p["held"])))
                bump("kept")
                mem["pending"] = None

        # ── the desk: every settled change of height, whose hand ──────────
        if h is not None:
            if last_h is None or abs(h - last_h) >= 1.0:
                if move_from is None and mem["settled_mm"] is not None \
                        and abs(h - mem["settled_mm"]) >= DESK_STEP_MM:
                    move_from = mem["settled_mm"]
                    move_mine = Desk.commanded()
                    move_started = now
                    act_peak = 0.0
                h_changed_at = now
                last_h = h
            if move_from is not None and act > act_peak:
                act_peak = act
            settled = now - h_changed_at >= DESK_SETTLE_S and not Desk.moving()
            if settled and mem["settled_mm"] is None:
                mem["settled_mm"] = h
                note("desk at {} ({})".format(cm(h), label(h)))
            elif settled and abs(h - mem["settled_mm"]) >= DESK_STEP_MM:
                frm = move_from if move_from is not None else mem["settled_mm"]
                r = Desk.result()
                if move_mine or r is not None:
                    how = r[0] if r is not None else "done"
                    note("I {} the desk {} → {} ({}, {:.0f}s; my sense felt {:.1f}mg of it)".format(
                        "raised" if h > frm else "lowered", cm(frm), cm(h), how,
                        r[3] if r is not None else now - move_started, act_peak))
                    if how != "arrived" and mem["pending"] is not None:
                        bump("cut")
                        if present:
                            note("(that move did not finish — not an invitation)")
                        else:
                            mem["resume_to"] = mem["pending"]["to"]
                            mem["resume_from"] = mem["pending"]["from"]
                            mem["can_move"] = True
                            retry_after = now + RETRY_REFUSED_S
                            note("(stopped short at {} — I will finish it once the way is "
                                 "clear, if they are still away)".format(cm(h)))
                        mem["pending"] = None
                else:
                    bump("their_moves")
                    ctx = " ({}, {})".format("present" if present else "nobody here", label(h))
                    note("they moved the desk {} → {}{}".format(cm(frm), cm(h), ctx))
                    p = mem["pending"]
                    if p is not None:
                        back = p["returned"] is not None and now - p["returned"] <= REVERSAL_S
                        undone = (h < p["to"]) == (p["from"] < p["to"])
                        if back and undone:
                            bump("undone")
                            note("...that undid my height {:.0f}s after they came back — a no".format(
                                now - p["returned"]))
                        else:
                            note("...my open invitation is moot now")
                        mem["pending"] = None
                mem["settled_mm"] = h
                move_from = None
                move_mine = False
            elif move_from is None:
                r = Desk.result()
                if r is not None:
                    note("a move of mine ended {} at {} without getting anywhere".format(
                        r[0], cm(r[2])))
                    if mem["pending"] is not None:
                        bump("cut")
                        if not present:
                            mem["resume_to"] = mem["pending"]["to"]
                            mem["resume_from"] = mem["pending"]["from"]
                            mem["can_move"] = True
                            retry_after = now + RETRY_REFUSED_S
                        mem["pending"] = None
        linked = Desk.connected()
        if linked != was_linked:
            note("desk link {}".format("back" if linked else "LOST"))
            if not linked:
                bump("link_lost")
            was_linked = linked

        # ── the one explicit channel ──────────────────────────────────────
        if Touch.pressed():
            bump("taps")
            mem["quiet_until"] = max(mem["quiet_until"], now + TAP_QUIET_S)
            if Desk.commanded():
                Desk.stop()
                note("tap on my screen while I was moving — stopped, and quiet for {}".format(
                    mins(TAP_QUIET_S)))
            else:
                note("tap on my screen — taking it as 'leave it', quiet for {}".format(
                    mins(TAP_QUIET_S)))

        # ── the act: the standing height, a minute after they leave ───────
        if (not present and mem["can_move"] and mem["pending"] is None
                and now >= mem["quiet_until"] and now >= retry_after
                and pir_quiet and Desk.connected() and not Desk.moving()
                and h is not None):
            resuming = mem["resume_to"] is not None
            target = mem["resume_to"] if resuming else STAND_MM
            if abs(target - h) < (DESK_STEP_MM if resuming else AT_HEIGHT_MM):
                mem["resume_to"] = None      # it got there after all
                mem["can_move"] = False
            elif Desk.move_to(target):
                if not resuming:
                    bump("my_moves")
                mem["pending"] = {"t": now, "from": mem["resume_from"] if resuming else h,
                                  "to": target, "returned": None}
                mem["can_move"] = False
                mem["resume_to"] = mem["resume_from"] = None
                if resuming:
                    note("finishing my move {} → {} — the way is clear again".format(cm(h), cm(target)))
                else:
                    note("moving the desk {} → {} — they {} {} and have been away {} "
                         "(standing while they are away; move {} today)".format(
                             cm(h), cm(target),
                             "sat" if label(h) == "sitting" else "stood", mins(mem["stay"]),
                             mins(now - (mem["left_at"] or now)), day["my_moves"]))
            else:
                retry_after = now + RETRY_REFUSED_S     # the body said why

        # ── accumulate ────────────────────────────────────────────────────
        for acc in (mem["minute"], mem["hour"], day):
            fold(acc, dt, pk, present, busy, working, mm, floor, pir_hi)

        # ── the minute ────────────────────────────────────────────────────
        m = mem["minute"]
        due = MINUTE_S if (present or working or m["their_moves"] or m["my_moves"] or m["taps"]) else QUIET_EVERY_S
        if now - mem["t_minute"] >= due:
            span = now - mem["t_minute"]
            note("min({}) | present {} | working {} busy {} | pir {} {}/min | range {} | desk {} | "
                 "peak max {:.1f} mean {:.2f} | floor {} | {} | {}Hz".format(
                     mins(span), pct(m["present"], m["span"]), pct(m["working"], m["span"]),
                     pct(m["busy"], m["span"]), pct(m["pir"], m["span"]), Pir.per_min(),
                     range_str(m), cm(h),
                     m["pk_max"], m["pk_sum"] / m["n"] if m["n"] else 0.0,
                     "?" if m["floor_min"] is None else "{:.2f}".format(m["floor_min"]),
                     hist_str(m["hist"]), Act.rate_hz()))
            mem["minute"] = fresh_acc()
            mem["t_minute"] = now

        # ── the hour ──────────────────────────────────────────────────────
        if now - mem["t_hour"] >= HOUR_S:
            a = mem["hour"]
            note("hour | present {} | working {} | pir {} | {} | taps {} | range {} | "
                 "peak max {:.1f} mean {:.2f} | floor {} | {} | link lost {}x".format(
                     mins(a["present"]), mins(a["working"]), pct(a["pir"], a["span"]),
                     moves_str(a), a["taps"], range_str(a), a["pk_max"],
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
                p = mem["pending"]
                note("day {} closed | present {} over {} visit(s) (longest {}), first {}, "
                     "last left {} | working {} (longest {}) | {} | taps {} | pir {} | "
                     "range {} | peak max {:.1f} mean {:.2f} | floor {} | {} | link lost {}x{} "
                     "— no reflection: condition 2 does not think".format(
                         day["date"], mins(day["present"]), day["visits"],
                         mins(day["longest_present"]), day["first_arrival"], day["last_leave"],
                         mins(day["working"]), mins(day["longest_working"]),
                         moves_str(day), day["taps"], pct(day["pir"], day["span"]),
                         range_str(day), day["pk_max"],
                         day["pk_sum"] / day["n"] if day["n"] else 0.0,
                         "?" if day["floor_min"] is None else "{:.2f}".format(day["floor_min"]),
                         hist_str(day["hist"]), day["link_lost"],
                         " | an invitation of mine is still waiting at {}".format(cm(p["to"]))
                         if p is not None else ""))
                keep = day["date"]
                day.clear()
                day.update(fresh_acc())
                day.update({"date": keep, "closed": True, "visits": 0,
                            "first_arrival": None, "last_leave": None,
                            "longest_present": 0.0, "longest_working": 0.0})

        await asyncio.sleep_ms(50)
