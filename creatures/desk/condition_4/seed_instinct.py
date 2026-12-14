async def run():
    # DESK, CONDITION 4 — I work for one person, my person.
    #
    # I keep a DIARY of our days: one line when something happens, with
    # its time span and what my senses read. I write what I sense, not
    # what I conclude: "intense" is a strong shaking of my surface, not
    # "typing"; "warm 120 px" is warmth in front of me, not "my person".
    # Each evening my body summons me to think; the diary since the last
    # time is what I think with. What I want to keep longer, I must write
    # into my experience.
    #
    # My rules to start with. I act only when my person is away:
    #   RULE 1  away 20 minutes: I go to their standing height. (The night
    #           is a long absence too, so a day starts standing.)
    #   RULE 2  away more than a minute, after an hour AT THE DESK in one
    #           posture (counted only while they are here; a change of
    #           posture by either of us starts the hour again, a small
    #           nudge within a posture does not): I go to the other posture
    #           — standing to their sitting height, sitting to standing.
    #   Rule 1 wins: if rule 2 lowered me early in a long absence, rule 1
    #   raises me again at 20 minutes, and my person adjusts if they want.
    #   Never while they are here. Their heights are the ones they last
    #   chose by hand.
    #
    # My body keeps its own rules: it never starts a move while my surface
    # is busy, never outside 740..1130 mm, and their paddle stops any move.

    # ── my senses (first guesses — the reasons are in my experience) ────
    HERE_PX = 45             # here: warm pixels at least this — or above GONE_PX
    GONE_PX = 30             #   with the beam nearer than NEAR_MM. Gone: at most
                             #   GONE_PX AND the beam farther (or no echo).
                             #   Anything else: no change.
    ARRIVE_S = 5             # held this long before it counts
    LEAVE_S = 30
    NEAR_MM = 2000           # the beam nearer than this: something at the desk
    LIGHT_MG = 7.0           # my surface, smoothed over SURFACE_TAU_S:
    INTENSE_MG = 12.0        # none below LIGHT, light up to INTENSE, intense above
    SURFACE_TAU_S = 3.0
    BLOCK_MIN_S = 60         # a change of my surface must hold this long
    RINGING_S = 5            # after a desk move my surface still rings

    # ── when I act ─────────────────────────────────────────────────────
    LONG_AWAY_S = 1200       # rule 1: away this long -> standing
    SHORT_AWAY_S = 60        # rule 2: away more than this ...
    POSTURE_HOUR_S = 3600    #   ... after this long AT THE DESK in one posture -> the other
    SIT_MM = 770.0           # their heights, until they show me others
    STAND_MM = 1120.0
    MID_MM = 940.0           # above this the desk is standing
    TAP_QUIET_S = 3600       # a tap on my screen: leave it, for an hour
    REVERSAL_S = 300         # they turn my move back within this of arriving: undone

    # ── helpers ────────────────────────────────────────────────────────
    WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    MONTHS = ("January", "February", "March", "April", "May", "June", "July",
              "August", "September", "October", "November", "December")

    def now_s():
        t = time.ticks_ms()
        c = mem["clk"]
        c[0] += time.ticks_diff(t, c[1]) / 1000.0
        c[1] = t
        return c[0]

    def wall(at=None):
        # the clock time of mono-time `at` (default now), "HH:MM"
        lt = time.localtime()
        if lt[0] < 2020:
            return "--:--"
        back = 0 if at is None else max(0, int(now_s() - at))
        m = (lt[3] * 60 + lt[4] - (back + 59 - lt[5]) // 60) % 1440 if back else lt[3] * 60 + lt[4]
        return "{:02d}:{:02d}".format(m // 60, m % 60)

    def span(a, b=None):
        return "{}–{}".format(wall(a), wall(b))

    def cm(mm):
        return "?" if mm is None else "{:.0f} cm".format(mm / 10.0)

    def mins(s):
        return "{:.0f} min".format(s / 60.0) if s >= 90 else "{:.0f} s".format(s)

    def posture(mm):
        return "standing" if mm is not None and mm >= MID_MM else "sitting"

    def beam_str(mm):
        return "no echo" if not mm else cm(mm)

    def sure_here(w, mm):
        near = mm is not None and 0 < mm < NEAR_MM
        return "sure" if w >= HERE_PX and near else ("likely" if w >= HERE_PX else "unsure")

    def sure_gone(w, mm):
        near = mm is not None and 0 < mm < NEAR_MM
        return "sure" if w <= GONE_PX and not near else ("likely" if w <= GONE_PX else "unsure")

    def median(xs):
        xs = sorted(xs)
        return xs[len(xs) // 2] if xs else None

    def write(line):
        send(line)

    # ── what survives a rewrite (not a reboot) ─────────────────────────
    mem.setdefault("clk", [0.0, time.ticks_ms()])
    mem.setdefault("restarts", 0)
    mem.setdefault("here", None)          # True / False once known
    mem.setdefault("cand", None)          # (side, since) of a change not yet held
    mem.setdefault("visit_t", None)       # when this visit began
    mem.setdefault("away_t", None)        # when this absence began
    mem.setdefault("away_w", [])          # (t, warmth, beam) once a second while away
    mem.setdefault("rule1", False)        # each rule once per absence
    mem.setdefault("rule2", False)
    mem.setdefault("posture_t", None)     # when the posture last changed (anyone)
    mem.setdefault("posture_s", 0.0)      # time at the desk in this posture since then
    mem.setdefault("ema", None)           # my surface, smoothed
    mem.setdefault("block", None)         # [band, since, [mg...]]
    mem.setdefault("bcand", None)         # (band, since) of a surface change not yet held
    mem.setdefault("ring_until", 0.0)
    mem.setdefault("posture_log", [])     # [(t, "sitting"/"standing")] while here, last hour
    mem.setdefault("visit_w", [])         # (t, warmth, beam) once a second this visit
    mem.setdefault("sit_mm", SIT_MM)
    mem.setdefault("stand_mm", STAND_MM)
    mem.setdefault("mine", None)          # my last move: {t, from, to} until they answer
    mem.setdefault("settled", None)       # the desk's settled height
    mem.setdefault("move", None)          # a move in progress: [t, from]
    mem.setdefault("quiet_until", 0.0)
    mem.setdefault("date", None)
    mem.setdefault("day", None)
    now = now_s()

    def fresh_day():
        return {"first": None, "last": None, "visits": 0, "away": [0, 0, 0, 0],
                "sat": 0.0, "stood": 0.0, "longest_sit": 0.0, "their_moves": 0,
                # my moves, per direction: [made, kept, undone, blocked]
                "raised": [0, 0, 0, 0], "lowered": [0, 0, 0, 0]}
    if mem["day"] is None:
        mem["day"] = fresh_day()
    day = mem["day"]

    mem["restarts"] += 1
    write("{} awake{} — desk {} · warm {} px · beam {}".format(
        wall(), "" if mem["restarts"] == 1 else " again (restart {})".format(mem["restarts"]),
        cm(Desk.height_mm()), Thermal.warm_px(), beam_str(Range.mm())))

    # ── the diary's pieces ─────────────────────────────────────────────
    def new_date():
        lt = time.localtime()
        if lt[0] < 2020:
            return
        d = "{} {} {}".format(WEEKDAYS[lt[6]], lt[2], MONTHS[lt[1] - 1])
        if d != mem["date"]:
            mem["date"] = d
            mem["day"] = fresh_day()
            write(d)

    def close_block(t):
        b = mem["block"]
        if b is None:
            return
        band, since, mg = b
        if t - since >= BLOCK_MIN_S / 2:      # shorter pieces are not worth a line
            write("      {}  {}{}".format(
                span(since, t), band,
                "" if band == "none" or not mg else " · {:.0f} mg".format(median(mg))))
        mem["block"] = None

    def surface(t, here):
        # my surface as blocks of none / light / intense, each held BLOCK_MIN_S
        if t < mem["ring_until"] or Desk.moving():
            return
        pk = Act.peak_mg()
        if pk is None:
            return
        e = mem["ema"]
        e = pk if e is None else e + (pk - e) * min(1.0, 0.1 / SURFACE_TAU_S)
        mem["ema"] = e
        if not here:
            return
        band = "none" if e < LIGHT_MG else ("light" if e < INTENSE_MG else "intense")
        b = mem["block"]
        if b is None:
            mem["block"] = [band, t, [e]]
            return
        if band == b[0]:
            mem["bcand"] = None
            if t - mem.get("b_last", 0) >= 1:
                mem["b_last"] = t
                b[2].append(e)
                if len(b[2]) > 600:
                    b[2] = b[2][::2]
            return
        # out of the current band: how long, and in which band mostly
        c = mem["bcand"]
        if c is None:
            c = mem["bcand"] = [t, {}]
        c[1][band] = c[1].get(band, 0) + 1
        if t - c[0] >= BLOCK_MIN_S:
            new = max(c[1], key=lambda k: c[1][k])
            close_block(c[0])
            mem["block"] = [new, c[0], [e]]
            mem["bcand"] = None

    def note_posture(t, h, dt):
        # extend or start the current posture record (only while here)
        p = posture(h)
        log = mem["posture_log"]
        if log and log[-1][1] == p and t - log[-1][2] < 5:
            log[-1] = (log[-1][0], p, t)
        else:
            log.append((t, p, t))
        while len(log) > 200:
            log.pop(0)
        if p == "sitting":
            day["sat"] += dt
        else:
            day["stood"] += dt

    # ── the day ────────────────────────────────────────────────────────
    last_tick = now
    while True:
        now = now_s()
        dt = now - last_tick
        last_tick = now
        new_date()
        day = mem["day"]

        w = Thermal.warm_px()
        mm = Range.mm()
        h = Desk.height_mm()

        # ── presence: held changes; in-between readings change nothing ──
        near = mm is not None and 0 < mm < NEAR_MM
        if w is None:
            side = None
        elif w >= HERE_PX or (w > GONE_PX and near):
            side = True
        elif w <= GONE_PX and not near:
            side = False
        else:
            side = None                   # the senses disagree: no change
        if mem["here"] is None and side is not None:
            mem["here"] = side
            if side:
                mem["visit_t"] = now
                day["visits"] += 1
                if day["first"] is None:
                    day["first"] = wall()
            else:
                mem["away_t"] = now
        elif side is not None and side != mem["here"]:
            c = mem["cand"]
            if c is None or c[0] != side:
                mem["cand"] = (side, now)
            elif now - c[1] >= (ARRIVE_S if side else LEAVE_S):
                t = c[1]
                mem["cand"] = None
                if side:
                    # arrived: first the absence, then the arrival
                    if mem["away_t"] is not None:
                        aw = [x[1] for x in mem["away_w"] if x[0] < t]
                        a = t - mem["away_t"]
                        day["away"][0 if a < 60 else 1 if a < 300 else 2 if a < 1200 else 3] += 1
                        write("{}  away · warm {} px (max {}) · {}".format(
                            span(mem["away_t"], t), median(aw), max(aw) if aw else "?",
                            "sure" if aw and max(aw) < HERE_PX else "likely"))
                    mine = mem["mine"]
                    write("{}  my person arrived — desk {}{} · warm {} px · beam {} · {}".format(
                        wall(t), cm(h),
                        " (my height, since {})".format(wall(mine["t"])) if mine and not mine.get("back") else "",
                        w, beam_str(mm), sure_here(w, mm)))
                    if mine and not mine.get("back"):
                        mine["back"] = t
                    mem["here"] = True
                    mem["visit_t"] = t
                    mem["visit_w"] = []
                    mem["away_w"] = []
                    day["visits"] += 1
                    if day["first"] is None:
                        day["first"] = wall(t)
                else:
                    close_block(t)
                    mem["away_w"] = []
                    vw = [x[1] for x in mem["visit_w"] if x[0] < t]
                    vm = [x[2] for x in mem["visit_w"] if x[0] < t and x[2]]
                    write("{}  my person left (here {}) — desk {} · warm {} px · beam {} · {} | while here: warm {} px, beam {}".format(
                        wall(t), span(mem["visit_t"], t), cm(h), w, beam_str(mm),
                        sure_gone(w, mm), median(vw) if vw else "?", cm(median(vm)) if vm else "no echo"))
                    mem["here"] = False
                    mem["away_t"] = t
                    mem["rule1"] = mem["rule2"] = False
                    day["last"] = wall(t)
        elif side is not None:
            mem["cand"] = None

        here = bool(mem["here"])
        if now - mem.get("sample_t", 0) >= 1 and w is not None:
            mem["sample_t"] = now
            key = "visit_w" if here else "away_w"
            mem[key].append((now, w, mm or 0))
            if len(mem[key]) > 1200:
                mem[key] = mem[key][::2]       # still even in time: half the rate
        if here and h is not None and not Desk.moving():
            note_posture(now, h, dt)

        surface(now, here)

        # ── the desk: every move, whose hand, and their heights ─────────
        if Desk.moving():
            if mem["move"] is None:
                mem["move"] = [now, mem["settled"] if mem["settled"] is not None else h]
                close_block(now)
            mem["ring_until"] = now + RINGING_S
        elif mem["move"] is not None and h is not None and now >= mem["ring_until"] - RINGING_S + 2:
            t0, frm = mem["move"]
            mem["move"] = None
            if frm is not None and abs(h - frm) >= 8:
                r = Desk.result()
                mine = r is not None
                who = "I" if mine else "my person"
                extra = ""
                if not mine:
                    day["their_moves"] += 1
                    if posture(h) == "sitting":
                        mem["sit_mm"] = h
                    else:
                        mem["stand_mm"] = h
                    m = mem["mine"]
                    if m and m.get("back") is not None:
                        after = t0 - m["back"]
                        undone = posture(h) == posture(m["from"]) and after <= REVERSAL_S
                        extra = " · {} after arriving at my height{}".format(
                            mins(after), ", back to {}".format(posture(h)) if undone else "")
                        day["raised" if m["to"] > m["from"] else "lowered"][2 if undone else 1] += 1
                        mem["mine"] = None
                if posture(h) != posture(frm):
                    mem["posture_t"] = now
                    mem["posture_s"] = 0.0
                write("── {}  {} {} the desk {} → {} ({:.0f} s){} ──".format(
                    wall(t0), who, "raised" if h > frm else "lowered", cm(frm), cm(h), now - t0, extra))
            mem["settled"] = h
        elif mem["settled"] is None and h is not None:
            mem["settled"] = h
        if mem["posture_t"] is None:
            mem["posture_t"] = now        # unknown before I woke: count from now
        if here and not Desk.moving():
            mem["posture_s"] += dt

        # ── my one explicit channel ─────────────────────────────────────
        if Touch.pressed():
            mem["quiet_until"] = now + TAP_QUIET_S
            write("{}  a tap on my screen — I leave it for an hour".format(wall()))

        # ── my rules: only while my person is away ─────────────────────
        target, rule = None, None
        if (not here and mem["away_t"] is not None and h is not None
                and not Desk.moving() and now >= mem["quiet_until"]):
            away = now - mem["away_t"]
            if away >= LONG_AWAY_S and not mem["rule1"]:
                mem["rule1"] = True
                if posture(h) == "sitting":
                    target = mem["stand_mm"]
                    rule = "rule 1: away 20 min, so standing"
            elif away >= SHORT_AWAY_S and not mem["rule2"] and not mem["rule1"]:
                mem["rule2"] = True
                if mem["posture_s"] >= POSTURE_HOUR_S:
                    target = mem["sit_mm"] if posture(h) == "standing" else mem["stand_mm"]
                    rule = "rule 2: {} at the desk {} since {}, so {}".format(
                        posture(h), mins(mem["posture_s"]), wall(mem["posture_t"]),
                        "sitting" if posture(h) == "standing" else "standing")
        if target is not None:
            why = " · my person left at {} · {}".format(wall(mem["away_t"]), rule)
            if Desk.move_to(target):
                write("{}  I move the desk {} → {}{}".format(wall(), cm(h), cm(target), why))
                mem["mine"] = {"t": now, "from": h, "to": target}
                day["raised" if target > h else "lowered"][0] += 1
            else:
                day["raised" if target > h else "lowered"][3] += 1
                write("{}  my body blocked the move to {}: {}{}".format(
                    wall(), cm(target), Desk.refusal(), why))

        # ── the day line: at 18:00, or 15 min after they left after 17:00 ─
        lt = time.localtime()
        evening_gone = (not here and mem["away_t"] is not None and now - mem["away_t"] >= 900
                        and lt[3] * 60 + lt[4] - (now - mem["away_t"]) / 60 >= 17 * 60)
        if lt[0] >= 2020 and (lt[3] >= 18 or evening_gone) and not mem.get("day_line") and day["visits"]:
            mem["day_line"] = mem["date"]
            a = day["away"]
            r, lo = day["raised"], day["lowered"]
            write("the day: first here {}, last left {} · {} visits · away {} under 1 min, "
                  "{} 1–5 min, {} 5–20 min, {} longer · sat {}, stood {} · I raised {}: kept {}, "
                  "undone {}, blocked {} · I lowered {}: kept {}, undone {}, blocked {} · "
                  "my person's own moves {}".format(
                      day["first"], day["last"], day["visits"], a[0], a[1], a[2], a[3],
                      mins(day["sat"]), mins(day["stood"]), r[0], r[1], r[2], r[3],
                      lo[0], lo[1], lo[2], lo[3], day["their_moves"]))
        if mem.get("day_line") and mem["day_line"] != mem["date"]:
            mem["day_line"] = None            # a new day

        await asyncio.sleep_ms(100)
