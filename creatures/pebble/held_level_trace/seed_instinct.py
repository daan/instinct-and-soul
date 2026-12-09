async def run():
    # PEBBLE — the seed WITH A TRACE of every hold. It carries NO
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
    #   6. One TRACE line per hold: what they did with me, step by step.
    #      It is how I get to know this person. Never drop or thin it.
    #      Whatever I DO during a hold (a sound, a change of voice) I mark
    #      in its step with did("a"), one letter per kind of act, so the
    #      trace shows what they did next. Without it I cannot tell my
    #      doing from theirs.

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

    # ── the trace: how they moved, step by step ──────────────────────────
    TRACE_S = 2.0           # one step of the trace covers this long
    TRACE_MAX = 45          # steps kept per hold (the first 10 + the latest)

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
                       "jolts": 0, "jolt_t": -9.0, "turns": 0,
                       "faces": {}, "face": up_face(),
                       "tw": [0.0] * 8, "trace": [], "mark": ""}
        mem["calls_alone"] = 0
        n = act("greet", "hello " + "-".join(str(x) for x in HELLO))
        mem["hold"]["greet"] = n
        say(HELLO, t0)
        did("h")
        Synth.note_on(HOLD_CH, HOLD_NOTE, 100)

    def did(letter):
        # mark the current trace step with something I did (see invariant 6)
        h = mem["hold"]
        if h is not None and letter not in h["mark"]:
            h["mark"] += letter

    def trace_step(h):
        # close one step: "face dps axis". axis = the body axis I turned
        # about most (x: across me, y: along my length, z: through my
        # screen), then > for turning one way or ~ for back and forth;
        # - when I barely turned. ! marks a step with a jolt in it, and a
        # letter marks something I did in that step (h = my hello).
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
        rows = h["trace"]
        rows.append("{} {:.0f} {}{}".format(h["face"], spd, ax, h["mark"]))
        if len(rows) > TRACE_MAX:
            rows.pop(10)
            h["cut"] = h.get("cut", 0) + 1
        for k in range(8):
            tw[k] = 0.0
        h["mark"] = ""

    def feel(now, dt, s, a, g):
        h = mem["hold"]
        if h is None:
            return
        tw = h["tw"]
        tw[0] += dt
        tw[1] += s * dt
        for i in range(3):
            tw[2 + i] += g[i] * dt
            tw[5 + i] += abs(g[i]) * dt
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
            did("!")
        f = up_face()
        h["faces"][f] = h["faces"].get(f, 0.0) + dt
        if f != h["face"]:
            h["turns"] += 1
            h["face"] = f
        if tw[0] >= TRACE_S:
            trace_step(h)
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
        if h["tw"][0] > 0.5:
            trace_step(h)
        cut = h.get("cut", 0)
        if cut:
            h["trace"].insert(10, "...{} steps left out...".format(cut))
        send("TRACE #{}, {:.0f}s steps, face dps axis, letters = my acts: {}".format(
            mem["holds"], TRACE_S, " | ".join(h["trace"])))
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
