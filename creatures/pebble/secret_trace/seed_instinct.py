async def run():
    # PEBBLE — the seed of the SECRET condition, WITH A TRACE of every hold. It feels being held, voices
    # it, calls when left alone, writes down what it did and what followed
    # — and it keeps ONE SECRET for the person to find.
    #
    # THE SECRET (this version): hold me level, screen up, and still, for
    # 1.5 seconds. Found -> a rising tune, and the secret's ACT gets its
    # OUTCOME. Put down without it -> "not found". A found secret is spent:
    # the next version of me needs a new one.
    #
    # WARMER / COLDER: while the secret is unfound I tick. The warmer they
    # are, the faster and higher the ticks; cold is slow and low. This is
    # the one language the person learns, so it never changes: a new secret
    # rewrites warmth() and nothing in hint(). When they are on it the ticks
    # stop and three slow notes climb: "yes, keep it" — then the found tune.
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
    #   6. Exactly one secret per version, opened as an ACT when the hold
    #      begins and closed with an OUTCOME: found after Ns / not found.
    #      Once found it is spent: later holds are free play until my
    #      next version brings a new secret.
    #   7. warmth() is the secret; hint() is how warm sounds. Never touch
    #      hint(): faster and higher always means warmer.
    #   8. One TRACE line per hold: what they did with me, step by step.
    #      It is my only sight of HOW they moved — never drop or thin it.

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

    # ── judgment: the voice (audition with the tuner's `program`) ────────
    HOLD_CH, HOLD_PROG, HOLD_NOTE = 0, 89, 69   # warm pad, rides the hand
    CALL_CH, CALL_PROG = 1, 11                  # vibraphone
    HINT_CH, HINT_PROG = 2, 115                 # woodblock: warmer / colder
    HELLO, BYE, CALL = (64, 67), (67, 62), (69, 64)

    # ── judgment: the secret ─────────────────────────────────────────────
    SECRET = "hold me level, screen up, and still for 1.5s"
    LEVEL_DEG = 12.0        # this close to screen-up counts as level
    SECRET_HOLD_S = 1.5     # level and quiet (under QUIET_DPS) this long
    STAY = (72, 76, 79)     # "yes — keep it": one note per third of the wait
    FOUND = (84, 88, 91, 96)

    # ── the trace: how they moved, step by step ──────────────────────────
    TRACE_S = 2.0           # one step of the trace covers this long
    TRACE_MAX = 45          # steps kept per hold (the first 10 + the latest)

    # ── judgment: being alone ────────────────────────────────────────────
    CALL_AFTER_S = 45.0     # first call this long after being let go
    CALL_EVERY_S = 90.0     # then this often
    CALLS_MAX = 6           # per stretch alone
    ANSWER_WINDOW_S = 30.0  # held this soon after a call = answered

    if IV == 1:
        mem.clear()         # a first version is a new life: nothing carries over
    for k, v in (("act_n", 0), ("holds", 0), ("calls_alone", 0),
                 ("open_call", None), ("hold", None), ("free_since", None),
                 ("lay_up", None), ("spent_iv", 0)):
        mem.setdefault(k, v)
    mem.setdefault("tremor", Calc.Tremor())
    mem.setdefault("hand", Calc.Gate(FREE_TREMOR, HELD_TREMOR,
                                     rise_hold_s=HELD_AFTER_S,
                                     fall_hold_s=FREE_AFTER_S))
    mem.setdefault("pose", Calc.Madgwick())
    trem, hand, pose = mem["tremor"], mem["hand"], mem["pose"]
    spin = Calc.Ema(0.3)    # slow rotation, dps (scratch: rebuilt in a blink)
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
    Synth.program(HINT_CH, HINT_PROG)
    Synth.control_change(HINT_CH, 7, 127)
    Synth.control_change(HINT_CH, 11, 127)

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
                       "jolts": 0, "jolt_t": -9.0, "turns": 0,
                       "faces": {}, "face": up_face(),
                       "found": None, "lvl_s": 0.0, "tick_t": 0.0, "stay_n": 0,
                       "tw": [0.0] * 10, "trace": [], "mark": ""}
        mem["calls_alone"] = 0
        n = act("greet", "hello " + "-".join(str(x) for x in HELLO))
        mem["hold"]["greet"] = n
        # a found secret is spent: until my next version brings a new one,
        # a hold is free play — no secret, no ticks
        mem["hold"]["secret"] = (None if mem["spent_iv"] == IV
                                 else act("secret", SECRET))
        say(HELLO, t0)
        Synth.note_on(HOLD_CH, HOLD_NOTE, 100)

    def warmth(s):
        # THE SECRET, as one judgment: (how warm 0.0..1.0, on it right now?)
        # 0.0 is as wrong as they can be, 1.0 is exactly it. Here: how close
        # my screen is to pointing straight up; on it = level and quiet.
        uz = max(-1.0, min(1.0, pose.up()[2]))
        off = math.degrees(math.acos(uz))
        return 1.0 - off / 180.0, off < LEVEL_DEG and s < QUIET_DPS

    def hint(w, now, h):
        # HOW WARM SOUNDS — fixed, see invariant 7. Cold: a low tick every
        # 1.2 s. Warm: ticks climb two octaves and quicken to ten a second.
        w = max(0.0, min(1.0, w))
        if now - h["tick_t"] >= 0.09 + 1.1 * (1.0 - w) ** 1.5:
            h["tick_t"] = now
            Synth.note(HINT_CH, 60 + int(24 * w), 50, 110)

    def trace_step(h):
        # close one step: "face dps axis warmth". axis = the body axis I
        # turned about most (x: across me, y: along my length, z: through
        # my screen), then > for turning one way or ~ for back and forth;
        # - when I barely turned. warmth 0..1, or - with no secret open;
        # * marks the step in which the secret was found.
        tw = h["tw"]
        t = tw[0] or 1.0
        spd = tw[1] / t
        ax = "-"
        if spd >= QUIET_DPS:
            i = 0
            if tw[6] > tw[5 + i]:
                i = 1
            if tw[7] > tw[5 + i]:
                i = 2
            ax = "xyz"[i] + (">" if abs(tw[2 + i]) > 0.4 * tw[5 + i] else "~")
        w = "-" if tw[9] <= 0.0 else "{:.1f}".format(tw[8] / tw[9])
        rows = h["trace"]
        rows.append("{} {:.0f} {} {}{}".format(h["face"], spd, ax, w, h["mark"]))
        if len(rows) > TRACE_MAX:
            rows.pop(10)
            h["cut"] = h.get("cut", 0) + 1
        for k in range(10):
            tw[k] = 0.0
        h["mark"] = ""

    def feel(now, dt, s, a, g):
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
        if abs(am - 1.0) > JOLT_G and now - h["jolt_t"] > 0.5:
            h["jolts"] += 1
            h["jolt_t"] = now
        f = up_face()
        h["faces"][f] = h["faces"].get(f, 0.0) + dt
        if f != h["face"]:
            h["turns"] += 1
            h["face"] = f
        Synth.control_change(HOLD_CH, 11, int(min(127, 40 + s * 1.0)))

        w = None
        if h["secret"] is not None and h["found"] is None:
            w, on_it = warmth(s)
            if on_it:
                # STAY: the ticks stop and three slow notes climb while they
                # keep it; leaving starts the climb over (fixed, like hint)
                if h["lvl_s"] >= h["stay_n"] * SECRET_HOLD_S / 3.0:
                    Synth.note(CALL_CH, STAY[min(2, h["stay_n"])], 300, 100)
                    h["stay_n"] += 1
                h["lvl_s"] += dt
            else:
                h["lvl_s"] = 0.0
                h["stay_n"] = 0
                hint(w, now, h)
            if h["lvl_s"] >= SECRET_HOLD_S:
                h["found"] = now - h["t0"]
                mem["spent_iv"] = IV
                outcome(h["secret"], "found after {:.0f}s".format(h["found"]))
                say(FOUND, now, vel=100, step=0.14)
                h["mark"] = "*"

        tw = h["tw"]
        tw[0] += dt
        tw[1] += s * dt
        for i in range(3):
            tw[2 + i] += g[i] * dt
            tw[5 + i] += abs(g[i]) * dt
        if w is not None:
            tw[8] += w * dt
            tw[9] += dt
        if tw[0] >= TRACE_S:
            trace_step(h)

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
        if h["secret"] is not None and h["found"] is None:
            outcome(h["secret"], "not found, put down after {:.0f}s".format(
                held_s))
        if h["tw"][0] > 0.5:
            trace_step(h)
        cut = h.get("cut", 0)
        if cut:
            h["trace"].insert(10, "...{} steps left out...".format(cut))
        send("TRACE #{}, {:.0f}s steps, face dps axis warmth: {}".format(
            mem["holds"], TRACE_S, " | ".join(h["trace"])))
        faces = " ".join("{}:{:.0f}s".format(f, v) for f, v in
                         sorted(h["faces"].items(), key=lambda kv: -kv[1]))
        send("HOLD #{}: {:.0f}s | quiet {:.0f}s, moderate {:.0f}s, lively "
             "{:.0f}s, peak {:.0f}dps | {} jolts, {} turns | up: {} | "
             "before it: {}s alone, {} calls{} | secret: {}".format(
                 mem["holds"], held_s, h["quiet"], h["mid"], h["lively"],
                 h["peak"], h["jolts"], h["turns"], faces, h["alone"],
                 h["calls"], "" if h["answered"] is None else
                 ", answered after {:.0f}s".format(h["answered"]),
                 "free play, already found" if h["secret"] is None else
                 "not found" if h["found"] is None else
                 "found after {:.0f}s".format(h["found"])))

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
            feel(now, dt, s, a, g)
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
