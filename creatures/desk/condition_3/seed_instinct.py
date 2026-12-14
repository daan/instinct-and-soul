async def run():
    # DESK, CONDITION 3 — standing when they are away, and I think about it.
    #
    # The rule I start with is condition 2's with condition 1's guard: when
    # they have been here five minutes and then leave, I rise to the
    # standing height a minute later, if I am not there already. I never
    # lower myself. Sitting is theirs, with their own hand.
    #
    # What is new is that I THINK, twice a day. My body summons me at
    # lunch and in the evening — when an absence has lasted 20 minutes —
    # and nothing else does: reflect() is only written down. Between those
    # two moments I write what happened, and what I write is all I will
    # have to think with. So I write the working day as EVENTS: a new line
    # whenever the work changes — typing, a pause, sitting still, leaning
    # back, leaving — each with how long the last thing lasted. A long
    # stretch of steady typing is ONE line. My own moves are marked in the
    # same stream, so I can see what came before and after them.
    #
    # My body keeps the rules that are not mine: it never STARTS a move
    # while the surface is busy (their rule: never move while they are
    # busy), never outside 740..1130 mm, and their paddle stops any move.
    # It no longer forbids a move while they are here — whether I ever do
    # that, and when, is for me to find out; this seed does not.
    #
    # Readings taken while the desk is moving are mine, not theirs: the
    # motor shakes the surface harder than any typing. I do not count them.
    #
    # The lines (all stamped with the clock):
    #   TRACE   · typing 14m (mean 16mg) / · pause 40s / · still 6m /
    #           · leaning back 2m — one per change of what they are doing
    #   EVENTS  arrived / left, every settled height change and whose hand,
    #           my moves and how they ended, what they did about my height
    #           (kept / undone), refusals of my body, taps, the desk link
    #   ROLL-UPS "the day so far" when an absence reaches 15 minutes (so it
    #           is there when I am summoned), an hour line, a day line at
    #           DAY_CLOSE_HOUR — each leading with the rhythm of sitting and
    #           standing, because that is what this desk is for

    # ── the two heights, theirs (2026-12-09/10, the new office) ───────────
    SIT_MM = 770.0
    STAND_MM = 1110.0

    # ── when I move ───────────────────────────────────────────────────────
    PRESENT_MIN_S = 300.0    # they were here this long, then left: answer it
    AT_HEIGHT_MM = 30.0      # this near the standing height counts as there
    RETRY_REFUSED_S = 30.0   # my body refused: not again before this
    TAP_QUIET_S = 3600.0     # a tap on my screen: leave it, for an hour

    # ── the senses' first guesses (mine to retune; reasons in experience) ──
    PRESENT_PX = 25          # Thermal.warm_px() at or above this: someone
    ABSENT_PX = 22           # ...at or below this: nobody (empty desk max 21)
    ARRIVE_HOLD_S = 5.0      # a passer-by is not an arrival
    LEAVE_HOLD_S = 60.0      # nobody this long = they left; I move then
    TYPE_MG = 8.0            # Act.peak_mg() smoothed over TYPE_TAU_S above
    TYPE_LOW_MG = 7.0        # this: typing; below the lower edge: not.
    TYPE_TAU_S = 3.0         # Measured against their keyboard 2026-12-10
    PAUSE_S = 15.0           # typing gaps shorter than this stay ONE stretch
    PAUSE_LONG_S = 60.0      # a still stretch shorter than this is a "pause"
    PAUSE_MIN_S = 10.0       # ...and one shorter than this is not written
    LEAN_MM = 1000.0         # warm, but the beam reads farther (or nothing):
    LEAN_HOLD_S = 10.0       # leaning back / to one side — held this long
    KEPT_S = 600.0           # PRESENT at my height this long: they kept it
    REVERSAL_S = 300.0       # they undid my height within this of returning

    # ── the record ────────────────────────────────────────────────────────
    SO_FAR_AFTER_S = 900.0   # an absence this long: write "the day so far"
    DAY_CLOSE_HOUR = 22
    HOUR_S = 3600.0
    DESK_STEP_MM = 8.0
    DESK_SETTLE_S = 2.0
    AFTER_MOVE_S = 5.0       # the surface still rings this long after a move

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

    def dur(s):
        if s < 90:
            return "{:.0f}s".format(s)
        if s < 5400:
            return "{:.0f}m".format(s / 60.0)
        return "{}h{:02d}".format(int(s // 3600), int(s % 3600 // 60))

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

    def fresh_acc():
        return {"present": 0.0, "sit": 0.0, "stand": 0.0, "typing": 0.0,
                "stretches": 0, "longest_typing": 0.0, "pauses": 0, "still": 0.0,
                "lean": 0.0, "longest_sit": 0.0, "longest_stand": 0.0,
                "visits": 0, "my_moves": 0, "kept": 0, "undone": 0, "cut": 0,
                "their_up": 0, "their_down": 0, "refused": 0, "taps": 0, "link_lost": 0}

    def bump(key, n=1):
        for acc in (mem["hour"], day):
            acc[key] += n

    def most(key, v):
        for acc in (mem["hour"], day):
            if v > acc[key]:
                acc[key] = v

    def rhythm(a):
        # what this desk is for, first: how they sat and stood
        return ("sat {} (longest unbroken {}), stood {} (longest {}) | here {} over {} visit(s)"
                " | typing {} in {} stretch(es) (longest {}), {} pause(s), still {}, leaning back {}"
                " | my moves {}: kept {}, undone {}, cut short {}, refused {} | their moves up {} down {}").format(
            dur(a["sit"]), dur(a["longest_sit"]), dur(a["stand"]), dur(a["longest_stand"]),
            dur(a["present"]), a["visits"], dur(a["typing"]), a["stretches"],
            dur(a["longest_typing"]), a["pauses"], dur(a["still"]), dur(a["lean"]),
            a["my_moves"], a["kept"], a["undone"], a["cut"], a["refused"],
            a["their_up"], a["their_down"])

    # ── what survives my rewrites ─────────────────────────────────────────
    mem.setdefault("clk", [0.0, time.ticks_ms()])
    mem.setdefault("restarts", 0)
    gate = mem.setdefault("gate", Calc.Gate(ABSENT_PX, PRESENT_PX,
                                            rise_hold_s=ARRIVE_HOLD_S,
                                            fall_hold_s=LEAVE_HOLD_S))
    gate.low, gate.high = ABSENT_PX, PRESENT_PX                  # setdefault hands
    gate.rise_hold, gate.fall_hold = ARRIVE_HOLD_S, LEAVE_HOLD_S  # back the OLD gate
    typ = mem.setdefault("typ", Calc.Gate(TYPE_LOW_MG, TYPE_MG,
                                          rise_hold_s=0.0, fall_hold_s=PAUSE_S))
    typ.low, typ.high = TYPE_LOW_MG, TYPE_MG
    typ.rise_hold, typ.fall_hold = 0.0, PAUSE_S
    lean_g = mem.setdefault("lean", Calc.Gate(0.4, 0.6, min_hold_s=LEAN_HOLD_S))
    lean_g.rise_hold = lean_g.fall_hold = LEAN_HOLD_S
    mem.setdefault("act_ema", Calc.Ema(TYPE_TAU_S))
    mem["act_ema"].tau = TYPE_TAU_S
    mem.setdefault("settled_mm", None)
    mem.setdefault("left_at", None)
    mem.setdefault("stay", 0.0)             # how long the last visit lasted
    mem.setdefault("can_move", False)       # one move per absence
    mem.setdefault("so_far_done", True)     # "the day so far" once per absence
    mem.setdefault("pending", None)         # my open act: {t, from, to, returned}
    mem.setdefault("resume_to", None)       # a move of mine stopped short
    mem.setdefault("resume_from", None)
    mem.setdefault("quiet_until", 0.0)
    mem.setdefault("seg", None)             # the open trace entry: [kind, t0, act_sum, n]
    mem.setdefault("posture", None)         # [label, since] while present
    mem.setdefault("hour", fresh_acc())
    day = mem.setdefault("day", fresh_acc())
    day.setdefault("date", None)
    day.setdefault("closed", False)
    day.setdefault("first_arrival", None)
    day.setdefault("last_leave", None)
    mem.setdefault("t_hour", None)

    now = mono()
    if mem["restarts"] == 0:
        note("awake (condition 3: up to standing {} a minute after they leave, if they were "
             "here {}; I think at lunch and in the evening) — desk {} {} | warm {} px | "
             "range {} | act {}".format(
                 cm(STAND_MM), dur(PRESENT_MIN_S), Desk.kind(), cm(Desk.height_mm()),
                 Thermal.warm_px(), cm(Range.mm()),
                 "{}Hz".format(Act.rate_hz()) if Act.ok() else "ABSENT"))
        mem["restarts"] = 1
        if not Thermal.ok():
            note("(NO thermal camera — I cannot tell whether anyone is here; I will not move)")
        if Desk.kind() == "virtual":
            note("(my desk is a pretend one — it travels, but nothing in the room does)")
    else:
        mem["restarts"] += 1
        note("awake again (restart #{}) — counters kept | today so far: {}".format(
            mem["restarts"], rhythm(day)))
    if mem["t_hour"] is None:
        mem["t_hour"] = now

    def close_seg(t, why=""):
        s = mem["seg"]
        if s is None:
            return
        kind, t0 = s[0], s[1]
        d = t - t0
        mem["seg"] = None
        if d < 1.0:
            return
        if kind == "typing":
            bump("stretches")
            most("longest_typing", d)
            note("· typing {} (mean {:.0f}mg){}".format(dur(d), s[2] / s[3] if s[3] else 0.0, why))
        elif kind == "still":
            if d < PAUSE_MIN_S:
                return
            if d < PAUSE_LONG_S:
                bump("pauses")
                note("· pause {}{}".format(dur(d), why))
            else:
                note("· still {} (present, not typing){}".format(dur(d), why))
        elif kind == "lean":
            note("· leaning back {} (warm, the beam reads farther){}".format(dur(d), why))

    def close_posture(t):
        p = mem["posture"]
        if p is None:
            return
        d = t - p[1]
        most("longest_sit" if p[0] == "sitting" else "longest_stand", d)
        mem["posture"] = None

    last_h = Desk.height_mm()
    last_t = now
    h_changed_at = now
    move_from = None
    move_mine = False
    move_started = now
    retry_after = 0.0
    last_moving = -1e9
    was_linked = Desk.connected()
    while True:
        now = mono()
        dt = now - last_t
        last_t = now
        if dt < 0 or dt > 5.0:
            dt = 0.0

        # ── the senses, this instant ──────────────────────────────────────
        h = Desk.height_mm()
        mm = Range.mm()
        warm = Thermal.warm_px()
        moving = Desk.moving()          # mine or theirs: the surface lies now
        if moving:
            last_moving = now
        ringing = now - last_moving < AFTER_MOVE_S
        pk = Act.peak_mg()
        if ringing:                     # the motor's shaking is not their typing:
            act = mem["act_ema"].value() or 0.0     # not even fed to the average
        else:
            act = mem["act_ema"].update(pk if pk is not None else 0.0, now)

        # ── presence edges (warmth) ───────────────────────────────────────
        edge = gate.update(warm if warm is not None else 0, now)
        present = bool(gate.state)
        if edge is not None and edge[0] == "rise":
            bump("visits")
            away = "" if mem["left_at"] is None else " — {} away".format(dur(now - mem["left_at"]))
            if day["first_arrival"] is None:
                day["first_arrival"] = clock()
            mem["can_move"] = False
            mem["resume_to"] = None
            mem["so_far_done"] = True
            mem["posture"] = [label(h), now]
            p = mem["pending"]
            if p is not None and p["returned"] is not None:
                p["returned"] = now           # back again: the no-window restarts
            if p is not None and p["returned"] is None:
                p["returned"] = now
                p.setdefault("held", 0.0)
                note("back{} — desk at {} (I put it there; was {}) | warm {} px | range {}".format(
                    away, cm(h), cm(p["from"]), warm, cm(mm)))
            else:
                note("arrived{} | desk {} ({}) | warm {} px | range {}".format(
                    away, cm(h), label(h), warm, cm(mm)))
        elif edge is not None and edge[0] == "fall":
            stay = edge[2]
            close_seg(edge[1], " — then they left")
            close_posture(edge[1])
            mem["left_at"] = edge[1]
            mem["stay"] = stay
            mem["so_far_done"] = False
            p = mem["pending"]
            if p is not None and p["returned"] is not None:
                same = h is not None and abs(h - p["to"]) < 30.0
                note("...they left again after {} at my height{} — neither kept nor "
                     "undone; that invitation is closed".format(
                         dur(p.get("held", 0.0)), "" if same else " (and changed it)"))
                mem["pending"] = None
            mem["can_move"] = stay >= PRESENT_MIN_S
            day["last_leave"] = clock()
            note("left — after {} here | desk {} ({}){}".format(
                dur(stay), cm(h), label(h),
                " — too short a visit to answer" if not mem["can_move"] else
                " — already standing, nothing for me to do"
                if h is not None and abs(STAND_MM - h) < AT_HEIGHT_MM else ""))

        # ── what they are doing: the trace ────────────────────────────────
        # Boundaries are dated by when a change BEGAN (the gates keep that),
        # not by when it was confirmed. While their warmth is fading — the
        # minute before "left" is certain — nothing new is traced.
        if not ringing:
            typ.update(act, now)
        far = mm is not None and (mm == 0 or mm > LEAN_MM)
        fading = present and (warm is None or warm <= ABSENT_PX)
        if not fading:
            lean_g.update(1.0 if (present and far) else 0.0, now)
        if present and not fading:
            kind = "typing" if typ.state else ("lean" if lean_g.state else "still")
            s = mem["seg"]
            if s is None:
                mem["seg"] = [kind, now, 0.0, 0]
            elif s[0] != kind:
                was_typing = s[0] == "typing"
                tb = typ.since if was_typing != (kind == "typing") else lean_g.since
                tb = max(s[1], min(now, tb if tb is not None else now))
                close_seg(tb)
                mem["seg"] = [kind, tb, 0.0, 0]
            if kind == "typing" and not ringing:
                mem["seg"][2] += act
                mem["seg"][3] += 1
            for acc in (mem["hour"], day):
                acc["present"] += dt
                acc["sit" if label(h) == "sitting" else "stand"] += dt
                if kind == "typing":
                    acc["typing"] += dt
                elif kind == "still":
                    acc["still"] += dt
                else:
                    acc["lean"] += dt
            if mem["posture"] is None:
                mem["posture"] = [label(h), now]

        # ── my open act resolves as KEPT once they have been at it long enough ──
        p = mem["pending"]
        if p is not None and p["returned"] is not None and present:
            p["held"] = p.get("held", 0.0) + dt
            if p["held"] >= KEPT_S:
                note("they kept my height — {} at {} for {}".format(
                    label(h), cm(h), dur(p["held"])))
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
                h_changed_at = now
                last_h = h
            settled = now - h_changed_at >= DESK_SETTLE_S and not moving
            if settled and mem["settled_mm"] is None:
                mem["settled_mm"] = h
                note("desk at {} ({})".format(cm(h), label(h)))
            elif settled and abs(h - mem["settled_mm"]) >= DESK_STEP_MM:
                frm = move_from if move_from is not None else mem["settled_mm"]
                r = Desk.result()
                doing = (" — they were {}".format(
                    {"typing": "typing", "still": "still", "lean": "leaning back"}[mem["seg"][0]])
                    if present and mem["seg"] is not None else
                    " — nobody here" if not present else "")
                if present and label(frm) != label(h):
                    close_posture(now)
                    mem["posture"] = [label(h), now]
                if move_mine or r is not None:
                    how = r[0] if r is not None else "done"
                    note("── I {} the desk {} → {} ({}, {:.0f}s){} ──".format(
                        "raised" if h > frm else "lowered", cm(frm), cm(h), how,
                        r[3] if r is not None else now - move_started, doing))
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
                    bump("their_up" if h > frm else "their_down")
                    note("── they {} the desk {} → {}{} ──".format(
                        "raised" if h > frm else "lowered", cm(frm), cm(h), doing))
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
                    dur(TAP_QUIET_S)))
            else:
                note("tap on my screen — taking it as 'leave it', quiet for {}".format(
                    dur(TAP_QUIET_S)))

        # ── the act: the standing height, a minute after they leave ───────
        if (not present and mem["can_move"] and mem["pending"] is None
                and Thermal.ok() and now >= mem["quiet_until"] and now >= retry_after
                and Desk.connected() and not moving and h is not None):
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
                         "(move {} today)".format(
                             cm(h), cm(target),
                             "sat" if label(h) == "sitting" else "stood", dur(mem["stay"]),
                             dur(now - (mem["left_at"] or now)), day["my_moves"]))
            else:
                bump("refused")
                note("my body refused the move to {}: {}".format(cm(target), Desk.refusal()))
                retry_after = now + RETRY_REFUSED_S

        # ── the day so far, once an absence is long ───────────────────────
        if (not present and not mem["so_far_done"] and mem["left_at"] is not None
                and now - mem["left_at"] >= SO_FAR_AFTER_S):
            mem["so_far_done"] = True
            note("the day so far | {}".format(rhythm(day)))

        # ── the hour ──────────────────────────────────────────────────────
        if now - mem["t_hour"] >= HOUR_S:
            a = mem["hour"]
            if a["present"] > 0 or a["my_moves"] or a["their_up"] or a["their_down"]:
                note("hour | {} | taps {} | link lost {}x".format(rhythm(a), a["taps"], a["link_lost"]))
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
                note("day {} closed | {} | first {}, last left {} | taps {} | link lost {}x{}".format(
                    day["date"], rhythm(day), day["first_arrival"], day["last_leave"],
                    day["taps"], day["link_lost"],
                    " | an invitation of mine is still waiting at {}".format(cm(p["to"]))
                    if p is not None else ""))
                keep = day["date"]
                day.clear()
                day.update(fresh_acc())
                day.update({"date": keep, "closed": True,
                            "first_arrival": None, "last_leave": None})

        await asyncio.sleep_ms(100)
