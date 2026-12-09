async def run():
    # PEBBLE — the seed WITH AN EVENT TRACE of every hold. It carries NO
    # temperament: it feels being held, voices it, calls when left alone,
    # and writes down what it did and what followed. What any of it should
    # become is the character's to decide, one episode at a time.
    #
    # My sense of being held is MINE: built here, from the raw IMU, with
    # my own numbers — retune them freely. The body keeps its own frame
    # (EPISODE: lines) and I am summoned once when each episode ends; my
    # rewrites land while I lie at rest.
    #
    # INVARIANTS
    #   1. State that must outlive a rewrite lives in mem[...]; locals are
    #      scratch. setdefault at the top of run(), never in the loop.
    #   2. Never repurpose a key — new meaning, new name.
    #   3. Every act ships as a triplet: ACT#n INTENT .. ACTION .., then
    #      ACT#n OUTCOME .. — or the journal cannot teach me what worked.
    #   4. One roll-up line per handling, written the moment I feel it end.
    #   5. Loop at 20 ms or faster: tremor cannot be felt any slower.
    #   6. One TRACE per hold: what they did with me, event by event (a
    #      new entry whenever the movement changes). It is how I get to
    #      know this person. Never drop or thin it; sharpening it is
    #      welcome: it is my eyes. Whatever I DO during a hold (a sound, a
    #      change of voice) I mark in its entry with did("a"), one letter
    #      per kind of act (a number may follow, did("n67") for a note),
    #      so the trace shows what they did next. Without it I cannot
    #      tell my doing from theirs.

    # ── judgment: the hand (my sense of being held) ──────────────────────
    HELD_TREMOR = 0.8       # dps RMS shiver: above this, a hand holds me
    FREE_TREMOR = 0.5       # below this, no hand (this IMU lying still reads up to ~0.4)
    HELD_AFTER_S = 0.3      # the shiver must last this long to count
    FREE_AFTER_S = 1.5      # ...and be gone this long to count as let go
    MOVED_DEG = 3.0         # ...but a shiver starts a hold only once I have
                            # tilted this far from where I lay: typing and
                            # knocks shiver and turn me, they do not tilt me
    QUIET_DPS = 8.0         # slow |gyro| while held: under this, quiet holding
    LIVELY_DPS = 80.0       # over this: shaken, tossed, spun
    JOLT_G = 1.0            # |accel - 1g| above this: a knock or a drop
    JOLT_GAP_S = 0.12       # two knocks this close together count as one

    # ── the trace: how they moved, event by event ────────────────────────
    # A new entry starts when another face comes up, when the turning
    # starts, stops, reverses or changes axis, or when it crosses between
    # slow and lively. A long still stretch is ONE entry; a fast passage
    # is many short ones, so their rhythm can be read from the seconds.
    FACE_SURE_DEG = 38.0    # a new face counts once it is this close to up
                            # (the border between two faces is at 45)
    TURN_TAU_S = 0.08       # smoothing of the turning before I name its
                            # axis and direction
    SEG_HOLD_S = 0.12       # a change must last this long to start an entry
    FACE_GONE_DEG = 60.0    # ...or once I am this far off the old one
    LEAN_DEG = 25.0         # a tilt this far off the face, without another
                            # face coming up, is written as a lean (^deg)
    AXIS_STICK = 1.4        # another axis takes over only when it turns
                            # this much faster than the one I am on
    TRACE_MAX = 240         # entries kept per hold (the first 40 + the latest)
    TRACE_LINE = 60         # entries per TRACE line

    # ── judgment: the voice (audition with the tuner's `program`) ────────
    HOLD_CH, HOLD_PROG, HOLD_NOTE = 0, 89, 69   # warm pad, rides the hand
    CALL_CH, CALL_PROG = 1, 11                  # vibraphone
    HELLO, BYE, CALL = (64, 67), (67, 62), (69, 64)

    # ── judgment: being alone ────────────────────────────────────────────
    CALL_AFTER_S = 120.0    # first call this long after being let go
    CALL_EVERY_S = 90.0     # then this often
    CALLS_MAX = 6           # per stretch alone
    ANSWER_WINDOW_S = 30.0  # held this soon after a call = answered

    if IV == 1:
        mem.clear()         # a first version is a new life: nothing carries over
    for k, v in (("act_n", 0), ("holds", 0), ("calls_alone", 0),
                 ("open_call", None), ("hold", None), ("free_since", None),
                 ("lay_up", None)):
        mem.setdefault(k, v)
    mem.setdefault("tremor", Calc.Tremor())
    mem.setdefault("hand", Calc.Gate(FREE_TREMOR, HELD_TREMOR,
                                     rise_hold_s=HELD_AFTER_S,
                                     fall_hold_s=FREE_AFTER_S))
    mem.setdefault("pose", Calc.Madgwick())
    trem, hand, pose = mem["tremor"], mem["hand"], mem["pose"]
    spin = Calc.Ema(0.3)    # slow rotation, dps (scratch: rebuilt in a blink)
    turn = Calc.Ema(TURN_TAU_S)     # the turning per axis, lightly smoothed
    hand.low, hand.high = FREE_TREMOR, HELD_TREMOR      # retunes land
    hand.rise_hold, hand.fall_hold = HELD_AFTER_S, FREE_AFTER_S

    def clock():
        t = time.localtime()
        if t[0] >= 2020:
            return "{:02d}:{:02d}".format(t[3], t[4])
        return "t+{:.0f}m".format(time.ticks_ms() // 60000)

    def act(intent, action):
        mem["act_n"] += 1
        send("ACT#{} INTENT {} ACTION {} @{}".format(
            mem["act_n"], intent, action, clock()))
        return mem["act_n"]

    def outcome(n, what):
        send("ACT#{} OUTCOME {}".format(n, what))

    # ── the voice wakes ──────────────────────────────────────────────────
    Synth.program(HOLD_CH, HOLD_PROG)
    Synth.program(CALL_CH, CALL_PROG)
    for ch in (HOLD_CH, CALL_CH):
        Synth.control_change(ch, 11, 127)   # never trust inherited state
        Synth.pitch_bend(ch, 0)
        Synth.control_change(ch, 91, 50)
        Synth.control_change(ch, 7, 127)    # channel volume full (GM default 100)
    Synth.control_change(HOLD_CH, 11, 0)

    queue = []              # [(due_s, note, vel, ms)]

    def say(notes, now, vel=80, step=0.22, ms=260):
        for i, n in enumerate(notes):
            queue.append((now + i * step, n, vel, ms))

    def speak(now):
        while queue and now >= queue[0][0]:
            _, n, vel, ms = queue.pop(0)
            Synth.note(CALL_CH, n, ms, vel)

    def up_face():
        # which of my faces points up, from the fused pose (robust while
        # moving, where raw accel is not)
        f, off = Calc.face(pose.up())
        return f or "?"

    now = time.ticks_ms() / 1000.0
    if mem["free_since"] is None:
        mem["free_since"] = now
    send("v{} awake, {} ({} holds so far)".format(
        IV, "held" if hand.state else "free", mem["holds"]))

    # ── a hold: begins, is felt, ends ────────────────────────────────────
    def begin(t0):
        oc = mem["open_call"]
        answered = None
        if oc is not None and t0 - oc[1] <= ANSWER_WINDOW_S:
            answered = t0 - oc[1]
            outcome(oc[0], "held {:.0f}s after the call".format(answered))
        mem["open_call"] = None
        mem["holds"] += 1
        mem["hold"] = {"t0": t0, "alone": round(t0 - mem["free_since"]),
                       "calls": mem["calls_alone"], "answered": answered,
                       "quiet": 0.0, "mid": 0.0, "lively": 0.0, "peak": 0.0,
                       "jolts": 0, "jolt_t": -9.0, "jolt_on": False,
                       "turns": 0,
                       "faces": {}, "face": up_face(),
                       # the open trace entry: [face, kind, seconds, dps*s]
                       # + the furthest I leaned off that face, degrees,
                       # + the jolts in it
                       "sg": [up_face(), (0, "-"), 0.0, 0.0, 0.0, 0],
                       "cand": None, "trace": [], "mark": ""}
        mem["calls_alone"] = 0
        n = act("greet", "hello " + "-".join(str(x) for x in HELLO))
        mem["hold"]["greet"] = n
        say(HELLO, t0)
        did("h")
        Synth.note_on(HOLD_CH, HOLD_NOTE, 100)

    def did(letter):
        # mark the open trace entry with something I did (see invariant 6)
        h = mem["hold"]
        if h is not None and letter not in h["mark"]:
            h["mark"] += letter

    def kind(s, gt, on):
        # what the movement is right now: (band, turn). band 0 still,
        # 1 slow, 2 lively. turn = the axis I turn about most (x: across
        # me, y: along my length, z: through my screen) and which way
        # round (+ or -); "-" when I barely turn. `on` is the turn of the
        # open entry: its axis is kept unless another clearly leads.
        if s < QUIET_DPS:
            return (0, "-")
        m = [abs(gt[0]), abs(gt[1]), abs(gt[2])]
        if on != "-":
            m["xyz".index(on[0])] *= AXIS_STICK
        i = 0
        if m[1] > m[i]:
            i = 1
        if m[2] > m[i]:
            i = 2
        return (2 if s >= LIVELY_DPS else 1,
                "xyz"[i] + ("+" if gt[i] > 0 else "-"))

    def trace_close(h, face, k):
        # close the open entry as "face seconds dps turn" + marks, and
        # open the next one. ^40 = I was tipped up to 40 degrees off this
        # face (toward another one) in this entry; when the next entry is
        # still on the same face, they tipped me and came back. ! marks a
        # jolt (!3 = three jolts in this entry), a letter marks an act of
        # mine in that entry (h = my hello).
        sg = h["sg"]
        if sg[2] > 0.0:
            rows = h["trace"]
            rows.append("{} {:.1f}s {:.0f} {}{}{}{}".format(
                sg[0], sg[2], sg[3] / sg[2], sg[1][1],
                " ^{:.0f}".format(sg[4]) if sg[4] >= LEAN_DEG else "",
                "" if not sg[5] else "!" if sg[5] == 1 else "!{}".format(sg[5]),
                h["mark"]))
            if len(rows) > TRACE_MAX:
                rows.pop(40)
                h["cut"] = h.get("cut", 0) + 1
        h["sg"] = [face, k, 0.0, 0.0, 0.0, 0]
        h["cand"] = None
        h["mark"] = ""

    def feel(now, dt, s, a, g, gt):
        h = mem["hold"]
        if h is None:
            return
        if s < QUIET_DPS:
            h["quiet"] += dt
        elif s < LIVELY_DPS:
            h["mid"] += dt
        else:
            h["lively"] += dt
        h["peak"] = max(h["peak"], s)
        am = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
        # a jolt is counted where it BEGINS (the push past JOLT_G), so one
        # long shove is one jolt and a quick run of knocks is each its own
        hit = abs(am - 1.0) > JOLT_G
        if hit and not h["jolt_on"] and now - h["jolt_t"] > JOLT_GAP_S:
            h["jolts"] += 1
            h["jolt_t"] = now
            h["sg"][5] += 1
        h["jolt_on"] = hit
        up = pose.up()
        f, off = Calc.face(up)
        sg = h["sg"]
        sg[2] += dt
        sg[3] += s * dt
        lean = 90.0
        if sg[0] != "?":                    # how far off the entry's face
            c = up["XYZ".index(sg[0][0])] * (1.0 if sg[0][1] == "+" else -1.0)
            lean = math.degrees(math.acos(max(-1.0, min(1.0, c))))
        k = kind(s, gt, sg[1][1])
        if f is not None and f != sg[0] and (off < FACE_SURE_DEG
                                             or lean > FACE_GONE_DEG):
            trace_close(h, f, k)            # another face came up
        elif k != sg[1]:
            c = h["cand"]
            if c is None or c[0] != k:
                h["cand"] = (k, now)        # a change: does it last?
            elif now - c[1] >= SEG_HOLD_S:
                trace_close(h, sg[0], k)    # it did
        else:
            h["cand"] = None
        if lean > sg[4] and sg[0] != "?" and h["sg"] is sg:
            sg[4] = lean                    # (not on the entry just opened)
        f = f or "?"
        h["faces"][f] = h["faces"].get(f, 0.0) + dt
        if f != h["face"]:
            h["turns"] += 1
            h["face"] = f
        Synth.control_change(HOLD_CH, 11, int(min(127, 40 + s * 1.0)))

    def end(t_end, held_s):
        Synth.control_change(HOLD_CH, 11, 0)
        Synth.note_off(HOLD_CH, HOLD_NOTE)
        h = mem["hold"]
        mem["hold"] = None
        mem["free_since"] = t_end
        if h is None:
            return
        # the let-go is confirmed FREE_AFTER_S late; that tail was not a hold
        h["quiet"] = max(0.0, h["quiet"] - FREE_AFTER_S)
        n = act("farewell", "bye " + "-".join(str(x) for x in BYE))
        say(BYE, time.ticks_ms() / 1000.0, vel=60)
        outcome(h["greet"], "the hold lasted {:.0f}s".format(held_s))
        faces = " ".join("{}:{:.0f}s".format(f, v) for f, v in
                         sorted(h["faces"].items(), key=lambda kv: -kv[1]))
        trace_close(h, h["sg"][0], h["sg"][1])
        rows = h["trace"]
        cut = h.get("cut", 0)
        if cut:
            rows.insert(40, "...{} entries left out...".format(cut))
        parts = max(1, (len(rows) + TRACE_LINE - 1) // TRACE_LINE)
        for p in range(parts):
            send("TRACE #{} ({}/{}), face seconds dps turn, marks = my acts: "
                 "{}".format(mem["holds"], p + 1, parts, " | ".join(
                     rows[p * TRACE_LINE:(p + 1) * TRACE_LINE])))
        send("HOLD #{}: {:.0f}s | quiet {:.0f}s, moderate {:.0f}s, lively "
             "{:.0f}s, peak {:.0f}dps | {} jolts, {} turns | up: {} | "
             "before it: {}s alone, {} calls{}".format(
                 mem["holds"], held_s, h["quiet"], h["mid"], h["lively"],
                 h["peak"], h["jolts"], h["turns"], faces, h["alone"],
                 h["calls"], "" if h["answered"] is None else
                 ", answered after {:.0f}s".format(h["answered"])))

    # ── the loop ─────────────────────────────────────────────────────────
    t_prev = now
    last_call = None
    while True:
        now = time.ticks_ms() / 1000.0
        dt, t_prev = now - t_prev, now
        a = Imu.getAccel()
        g = Imu.getGyro()
        pose.update(a[0], a[1], a[2], g[0], g[1], g[2], now)
        s = spin.update(math.sqrt(g[0] * g[0] + g[1] * g[1] + g[2] * g[2]), now)
        gt = turn.update(g, now)
        tr = trem.update(g, now)
        if not hand.state:
            up = pose.up()
            if mem["lay_up"] is None or tr < FREE_TREMOR:
                mem["lay_up"] = up              # how I lie, while nothing stirs
            lu = mem["lay_up"]
            c = up[0] * lu[0] + up[1] * lu[1] + up[2] * lu[2]
            moved = math.degrees(math.acos(max(-1.0, min(1.0, c))))
            if moved < MOVED_DEG:
                tr = 0.0                        # a shivering desk is not a hand
        edge = hand.update(tr, now)

        if edge is not None and edge[0] == "rise":
            begin(edge[1])
        elif edge is not None and edge[0] == "fall":
            end(edge[1], edge[2])
            last_call = None

        if hand.state:
            feel(now, dt, s, a, g, gt)
        else:
            oc = mem["open_call"]
            if oc is not None and now - oc[1] > ANSWER_WINDOW_S:
                outcome(oc[0], "ignored ({:.0f}s, still alone)".format(
                    ANSWER_WINDOW_S))
                mem["open_call"] = None
            alone = now - mem["free_since"]
            due = (CALL_AFTER_S if last_call is None
                   else last_call - mem["free_since"] + CALL_EVERY_S)
            if (mem["calls_alone"] < CALLS_MAX and alone >= due
                    and mem["open_call"] is None):
                n = act("invite", "call " + "-".join(str(x) for x in CALL)
                        + " after {:.0f}s alone".format(alone))
                say(CALL, now)
                mem["open_call"] = (n, now)
                mem["calls_alone"] += 1
                last_call = now

        speak(now)
        await asyncio.sleep_ms(20)
