"""
ground_truth.py — a dashboard for a sensing day at the desk.

IT TALKS TO THE BOX OVER THE USB SERIAL CABLE AND NOTHING ELSE. No
network, no websocket, no spine: it opens one serial port and one webcam.
(The box's runtime has its own life over WiFi; when it cannot reach its
spine it says so on the same cable — "ws: error ENOTCONN" and the like.
Those lines are the BOX talking, they go to serial.log, and they are not
shown here unless you pass --verbose.)

What it shows, top to bottom:

    status bar   recording or not, the latest row from the box, the
                 camera's verdict, counts
    the day      left to right, the office hours (--hours 8-17):
                   desk height   an area graph, 60..130 cm
                   moves         ▲ up / ▼ down, where the table was moved
                                 (yellow: by hand, red: by the creature)
                   camera        █ someone AT the desk, ▒ someone near,
                                 · nobody (or only far people) — the truth
                   range         █ the beam reads nearer than --present-mm
                   pir           ░▒▓█ how much of that time the PIR was high
                   clips         ▲ a clip of someone coming closer, ▼ of
                                 someone going away, ▪ a table move, and a
                                 red ! where the camera and the sensors
                                 DISAGREED (events.csv, clips/)
                 one column is a few minutes, however wide the terminal is;
                 the graph is rebuilt from today's files at start, so
                 stopping and starting the app does not lose the morning
    log          what happened, rolling by: arrivals seen by the camera,
                 table moves, the box rebooting, recording on and off
    prompt       /rec on|off, /snap, /help, /quit

Where the numbers come from:

    the box      the runtime (main.py, TRUTH_ROWS) prints one raw row every
                 200 ms on USB, `GT,t_ms,mm,why,pir,height_mm,move,act_mg`
                 — range, PIR, the desk's height, whose move it is (0 still
                 / 1 theirs / 2 ours), the vibration peak — and reads
                 nothing back. Each row is stamped with this host's clock
                 on arrival and written to sense.csv.
    the webcam   one frame a second, a person detector (YOLO, class 0) on
                 it, one row per frame in labels.csv: host_t, iso,
                 n_person, conf, x0,y0,x1,y1 (the box that decided the
                 state, as fractions of the frame), box_w, box_h, at_desk,
                 n_near, n_far, state. Every box is one of three by its
                 size: FAR (shorter than --min-h: the people at the other
                 end of the lab — counted, never a trigger), NEAR (taller,
                 but narrower than --min-w), or AT THE DESK (at least
                 --min-w wide, centre inside --region: the camera rides on
                 the desk facing the chair, so a person there fills it).
                 The frame's state is desk / near / none ("none" = nobody,
                 or only far people).
    clips        frames go to disk ONLY around a TRIGGER, --clip-s seconds
                 before and after, as loose JPEGs named by their offset
                 plus one contact sheet (sheet.jpg) with the time, the
                 camera's state and the sensors' values on each tile — in
                 clips/<HHMMSS>_<trigger>/. The triggers:
                   cam-<from>-<to>  the camera's state changed and held
                                    for two frames (none / near / desk)
                   range-near/far   the beam crossed --present-mm and
                                    stayed there --range-hold-s
                   pir              a PIR rise after --pir-quiet-s of quiet
                   desk-theirs/mine the table started moving; the clip
                                    stays open until it stops (CLIP_MAX_S)
                 Triggers inside an open clip join it. When a clip closes,
                 each trigger is judged against the other side — did the
                 camera see what the beam or PIR claimed, did the sensors
                 notice what the camera saw, was anyone at the desk while
                 the table moved — and events.csv gets one row per trigger
                 with that verdict ("agree", "DISAGREE: ..."). The
                 DISAGREE clips are the ones to watch first. /snap saves
                 one frame by hand. Nothing is saved on a schedule.
    office hours outside --hours nothing is written, the camera is not
                 read, and the graph does not move. /rec on|off overrides
                 until the next boundary.

    hands        keyboard and mouse on THIS machine (X11): per second, the
                 number of key presses, mouse button presses and raw motion
                 events, in input.csv — counts only; the key codes are never
                 read (--no-input turns it off). Ground truth for the box's
                 busy sense.

Files: creatures/desk/logs/gt/<YYYYMMDD>/ — one directory per day, appended
to across restarts: sense.csv, labels.csv, events.csv, input.csv,
thermal.csv, serial.log, clips/. Everything
is in host time, so the two CSVs join on the nearest second.

While this runs it owns the USB port: stop it before `flash` or mpremote.

    uv sync --extra groundtruth            # once: ultralytics + opencv
    python tools/ground_truth.py           # the dashboard; Ctrl-C or /quit
    python tools/ground_truth.py --no-cam  # the box only, no webcam
    python tools/ground_truth.py --headless > gt.out 2>&1 &   # no screen

--bench: the box is running tools/sense_viz.py instead of the runtime. Its
rows are `t_ms,mm,why,pir,pir_g1,pir_g2` (no desk), it takes one-line
commands (display on|off|auto, log on|off, serial on|off, present <mm>,
status) which the prompt then sends, and it is told `display off` overnight.
"""

import argparse
import collections
import csv
import os
import re
import sys
import threading
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
LOGS = os.path.abspath(os.path.join(HERE, "..", "logs"))

# the runtime's row (main.py, TRUTH_ROWS): GT,t_ms,mm,why,pir,height_mm,move,act_mg
GT_ROW = re.compile(r"^GT,(\d+),(\d*),([a-z ]*),([01]?),(\d*),([012]),([\d.]*)(?:,([\d.]*))?\s*$")
# the bench tool's row (tools/sense_viz.py): t_ms,mm,why,pir,pir_g1,pir_g2
BENCH_ROW = re.compile(r"^(\d+),(\d+),([a-z ]+),([01]),([01]),([01])\s*$")
# the runtime's thermal row (main.py, THERMAL): TH,t_ms,med_raw,<768 u16 LE as hex>
TH_ROW = re.compile(r"^TH,(\d+),(\d+),([0-9a-f]{3072})\s*$")
TH_COLUMNS = ["host_t", "iso", "t_ms", "med_c", "max_c", "max_x", "max_y",
              "warm15", "warm25", "warm40", "frame_hex"]
TH_DELTAS = (1.5, 2.5, 4.0)            # warmNN = pixels more than N.N C above the median
SENSE_COLUMNS = ["host_t", "iso", "t_ms", "mm", "why", "pir", "height_mm", "move", "act_mg", "busy_mg"]
LABEL_COLUMNS = ["host_t", "iso", "n_person", "conf", "x0", "y0", "x1", "y1", "box_w", "box_h", "at_desk",
                 "n_near", "n_far", "state"]
EVENT_COLUMNS = ["host_t", "iso", "trigger", "detail", "verdict", "clip", "cam_state", "range_mm", "pir", "height_mm"]
CLIP_MAX_S = 40                        # a clip held open by a desk move ends here regardless
# What the camera sees, by the size of the boxes (fractions of the frame).
# Measured 2026-09-30 on 15k labelled frames: a person AT the desk is never
# under 0.3 wide or 0.6 tall (mostly 0.6-0.7 wide); the people at the far end
# of the lab are under 0.1 wide and 0.2 tall; in between, someone standing
# near the desk is 0.15-0.4 wide and 0.4-0.8 tall.
STATES = ("none", "near", "desk")      # none = nobody, or only far people
MOVES = {"0": "still", "1": "theirs", "2": "mine"}
# lines from the box worth showing without --verbose: its hardware coming up or failing
BOX_SHOW = ("range:", "pir:", "thermal:", "act:", "desk:", "reset cause")
BENCH_HELP = "box (--bench): display on|off|auto, log on|off, serial on|off, present <mm>, status, help"
LOCAL_HELP = "/rec on|off (override office hours until the next boundary), /snap, /help, /quit"


def iso(t):
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def hhmm(t):
    return iso(t)[11:19]


def day_str(t):
    return datetime.fromtimestamp(t).strftime("%Y%m%d")


def thermal_summary(t_ms, med_raw, hexframe):
    """One TH row as thermal.csv columns: the unit's median, the hottest
    pixel and where, how many pixels are warmer than the median by each of
    TH_DELTAS, and the raw frame (kept whole, so any rule can be tried
    later). degC = raw / 128 - 64; row-major 32x24 as the unit sees it."""
    import struct as _st
    px = _st.unpack("<768H", bytes.fromhex(hexframe))
    med = int(med_raw)
    hi = max(px)
    i = px.index(hi)
    warm = [sum(1 for v in px if v > med + d * 128) for d in TH_DELTAS]
    return [int(t_ms), "%.2f" % (med / 128 - 64), "%.2f" % (hi / 128 - 64),
            i % 32, i // 32] + warm + [hexframe]


class DayFiles:
    """The day's files under base/<YYYYMMDD>/, opened for append and
    reopened in the new day's directory when the date changes. One
    instance per thread."""

    def __init__(self, base):
        self.base = base
        self.day = None
        self.files = {}
        self.writers = {}

    def _roll(self, t):
        day = day_str(t)
        if day != self.day:
            self.close()
            self.day = day
            os.makedirs(os.path.join(self.base, day, "clips"), exist_ok=True)

    def path(self, t, *parts):
        self._roll(t)
        return os.path.join(self.base, self.day, *parts)

    def csv(self, name, columns, t):
        self._roll(t)
        if name not in self.writers:
            path = os.path.join(self.base, self.day, name)
            new = not os.path.exists(path) or os.path.getsize(path) == 0
            if not new:
                with open(path, newline="") as f:
                    head = f.readline().strip().split(",")
                if head != columns:
                    # written by an older version of this script: keep it
                    # beside, under a numbered name, and start a fresh file
                    k = 1
                    while os.path.exists("%s.%d.old" % (path, k)):
                        k += 1
                    os.rename(path, "%s.%d.old" % (path, k))
                    new = True
            f = open(path, "a", newline="")
            w = csv.writer(f)
            if new:
                w.writerow(columns)
            self.files[name], self.writers[name] = f, w
        return self.writers[name]

    def text(self, name, t):
        self._roll(t)
        if name not in self.files:
            self.files[name] = open(os.path.join(self.base, self.day, name), "a")
        return self.files[name]

    def flush(self):
        for f in self.files.values():
            f.flush()

    def close(self):
        for f in self.files.values():
            f.close()
        self.files, self.writers = {}, {}


class MoveTracker:
    """A desk move from start to stop as one event: (from_mm, to_mm, who).
    Fed the height and move columns row by row; used live and when the
    day's file is replayed at start."""

    def __init__(self):
        self.still_h = None
        self.frm = None
        self.who = None

    def feed(self, height, move):
        if not height:
            return None
        h = int(height)
        if move in ("1", "2"):
            if self.frm is None:
                self.frm = h if self.still_h is None else self.still_h
                self.who = MOVES[move]
            return None
        if self.frm is not None:
            ev = (self.frm, h, self.who)
            self.frm = None
            self.still_h = h
            return ev if abs(ev[1] - ev[0]) >= 5 else None
        self.still_h = h
        return None


# ---- the day, left to right ----------------------------------------------------------

class Timeline:
    """Today in one-minute bins, drawn as a graph the width of the screen."""

    H_LO, H_HI = 600, 1300          # mm: the graph's floor and ceiling
    ROWS = 6                        # text rows for the height graph
    BLOCKS = " ▁▂▃▄▅▆▇█"
    GUTTER = 8

    def __init__(self, h0, h1, present_mm):
        self.h0, self.h1, self.present_mm = h0, h1, present_mm
        self.lock = threading.Lock()
        self.day = None
        self.bins = {}

    def _bin(self, t):
        dt = datetime.fromtimestamp(t)
        if dt.date() != self.day:           # a new day: a clean graph
            self.day, self.bins = dt.date(), {}
        return self.bins.setdefault(dt.hour * 60 + dt.minute, {
            "rows": 0, "near": 0, "pir": 0, "h_sum": 0, "h_n": 0,
            "frames": 0, "person": 0, "at": 0, "up": None, "down": None,
            "ev_in": 0, "ev_out": 0, "ev_move": 0, "ev_bad": 0})

    def add_sense(self, t, mm, pir, height):
        with self.lock:
            b = self._bin(t)
            b["rows"] += 1
            if mm and 0 < int(mm) < self.present_mm:
                b["near"] += 1
            if pir == "1":
                b["pir"] += 1
            if height:
                b["h_sum"] += int(height)
                b["h_n"] += 1

    def add_label(self, t, state):
        with self.lock:
            b = self._bin(t)
            b["frames"] += 1
            if state != "none":
                b["person"] += 1
            if state == "desk":
                b["at"] += 1

    def add_move(self, t, frm, to, who):
        with self.lock:
            self._bin(t)["up" if to > frm else "down"] = who

    def add_event(self, t, trigger, bad=False):
        """A clip trigger: towards the desk (cam-none-near, range-near,
        pir, ...), away from it, or a desk move; bad = the other side
        disagreed."""
        with self.lock:
            b = self._bin(t)
            if trigger.startswith("desk-"):
                b["ev_move"] += 1
            elif trigger in ("cam-near-none", "cam-desk-none", "cam-desk-near", "range-far"):
                b["ev_out"] += 1
            else:
                b["ev_in"] += 1
            if bad:
                b["ev_bad"] += 1

    def load(self, day_dir):
        """Rebuild today's graph from the files already written — including
        the *.N.old ones an earlier version of this script left beside them."""
        import glob
        n = 0

        def files(name):
            return sorted(glob.glob(os.path.join(day_dir, name + ".*.old"))) + [os.path.join(day_dir, name)]

        for path in files("sense.csv"):
            try:
                with open(path, newline="") as f:
                    mt = MoveTracker()
                    for r in csv.DictReader(f):
                        if r.get("why") == "reboot":
                            continue
                        t = float(r["host_t"])
                        self.add_sense(t, r.get("mm", ""), r.get("pir", ""), r.get("height_mm", ""))
                        ev = mt.feed(r.get("height_mm", ""), r.get("move", ""))
                        if ev:
                            self.add_move(t, *ev)
                        n += 1
            except (OSError, ValueError, KeyError):
                pass
        for path in files("labels.csv"):
            try:
                with open(path, newline="") as f:
                    for r in csv.DictReader(f):
                        state = r.get("state") or (        # files from before the three classes
                            "desk" if r["at_desk"] == "1" else
                            "near" if r["n_person"] != "0" and float(r["box_h"] or 0) >= 0.3 else "none")
                        self.add_label(float(r["host_t"]), state)
                        n += 1
            except (OSError, ValueError, KeyError):
                pass
        for path in files("events.csv"):
            try:
                with open(path, newline="") as f:
                    for r in csv.DictReader(f):
                        self.add_event(float(r["host_t"]), r["trigger"], r["verdict"].startswith("DISAGREE"))
            except (OSError, ValueError, KeyError):
                pass
        return n

    def render(self, width, now=None):
        """A rich Text `width` cells wide."""
        from rich.text import Text
        now = now or time.time()
        cols = max(12, width - self.GUTTER)
        span = (self.h1 - self.h0) * 60
        start = self.h0 * 60
        agg = []
        with self.lock:
            today = self.day == datetime.fromtimestamp(now).date()
            for c in range(cols):
                m0 = start + c * span // cols
                m1 = max(m0 + 1, start + (c + 1) * span // cols)
                a = {"rows": 0, "near": 0, "pir": 0, "h_sum": 0, "h_n": 0,
                     "frames": 0, "person": 0, "at": 0, "up": None, "down": None,
                     "ev_in": 0, "ev_out": 0, "ev_move": 0, "ev_bad": 0}
                for m in range(m0, m1):
                    b = self.bins.get(m) if today else None
                    if b:
                        for k in ("rows", "near", "pir", "h_sum", "h_n", "frames", "person", "at",
                                  "ev_in", "ev_out", "ev_move", "ev_bad"):
                            a[k] += b[k]
                        a["up"] = b["up"] or a["up"]
                        a["down"] = b["down"] or a["down"]
                agg.append(a)

        out = Text()

        def label(s):
            out.append(("%-" + str(self.GUTTER) + "s") % s, style="grey62")

        # desk height: an area graph
        levels = []
        for a in agg:
            if a["h_n"]:
                h = a["h_sum"] / a["h_n"]
                frac = min(1.0, max(0.0, (h - self.H_LO) / (self.H_HI - self.H_LO)))
                levels.append(max(1, int(round(frac * self.ROWS * 8))))
            else:
                levels.append(0)
        for r in range(self.ROWS - 1, -1, -1):
            label("%3d cm" % (self.H_HI // 10) if r == self.ROWS - 1 else
                  "%3d cm" % (self.H_LO // 10) if r == 0 else
                  "height" if r == self.ROWS // 2 else "")
            row = "".join(self.BLOCKS[min(8, max(0, lv - r * 8))] for lv in levels)
            out.append(row, style="cyan")
            out.append("\n")

        label("moves")
        for a in agg:
            who = a["up"] or a["down"]
            ch = "◆" if a["up"] and a["down"] else "▲" if a["up"] else "▼" if a["down"] else " "
            out.append(ch, style="bold red" if who == "mine" else "bold yellow")
        out.append("\n")

        label("camera")
        for a in agg:
            if not a["frames"]:
                out.append(" ")
            elif a["at"] * 2 >= a["frames"]:
                out.append("█", style="green")
            elif a["person"] * 2 >= a["frames"]:
                out.append("▒", style="yellow")
            elif a["person"]:
                out.append("░", style="yellow")
            else:
                out.append("·", style="grey37")
        out.append("\n")

        label("range")
        for a in agg:
            if not a["rows"]:
                out.append(" ")
            elif a["near"] * 2 >= a["rows"]:
                out.append("█", style="blue")
            elif a["near"]:
                out.append("░", style="blue")
            else:
                out.append("·", style="grey37")
        out.append("\n")

        label("pir")
        for a in agg:
            if not a["rows"]:
                out.append(" ")
            elif not a["pir"]:
                out.append("·", style="grey37")
            else:
                out.append("░▒▓█"[min(3, a["pir"] * 4 // a["rows"])], style="magenta")
        out.append("\n")

        label("clips")
        for a in agg:
            if a["ev_bad"]:
                out.append("!", style="bold red")
            elif a["ev_in"] and a["ev_out"]:
                out.append("◆", style="bold green")
            elif a["ev_in"]:
                out.append("▲", style="bold green")
            elif a["ev_out"]:
                out.append("▼", style="bold white")
            elif a["ev_move"]:
                out.append("▪", style="bold yellow")
            else:
                out.append(" ")
        out.append("\n")

        # the hours, and where now is
        axis = [" "] * cols
        for h in range(self.h0, self.h1 + 1):
            c = min(cols - 2, (h - self.h0) * 60 * cols // span)
            for i, ch in enumerate("%02d" % h):
                if c + i < cols:
                    axis[c + i] = ch
        label("")
        out.append("".join(axis), style="grey62")
        out.append("\n")
        dt = datetime.fromtimestamp(now)
        minute = dt.hour * 60 + dt.minute
        label("")
        if start <= minute < start + span:
            c = min(cols - 1, (minute - start) * cols // span)
            out.append(" " * c + "▲ now %02d:%02d" % (dt.hour, dt.minute), style="bold white")
        else:
            out.append("outside office hours (%02d:00-%02d:00) — not recording" % (self.h0, self.h1),
                       style="grey62")
        return out


# ---- the serial side ---------------------------------------------------------------

class SerialLogger(threading.Thread):
    """The USB cable, and only that: rows to sense.csv and the timeline
    (while the session records), everything else to serial.log."""

    def __init__(self, session):
        super().__init__(daemon=True)
        self.s = session
        self.last = None            # (host_t, mm, why, pir, height, move)
        self.rows = 0
        self.th_rows = 0
        self.reboots = 0
        self.stop = threading.Event()
        self.err = None
        self._ser = None
        self._lock = threading.Lock()

    def send(self, cmd):
        with self._lock:
            if self._ser is None:
                return False
            try:
                self._ser.write((cmd.strip() + "\n").encode())
                return True
            except Exception as e:
                self.err = str(e)
                return False

    def run(self):
        import serial
        a = self.s.a
        df = DayFiles(self.s.base)
        moves = MoveTracker()

        def note(t, text):
            f = df.text("serial.log", t)
            f.write("%s %s\n" % (iso(t), text))
            f.flush()

        last_t_ms = None
        rng_cur = rng_cand = None        # the beam: near / far, confirmed and candidate
        rng_since = None
        pir_last_hi = None               # when the PIR was last high
        was_moving = False

        def event(t, trigger, detail, hold=None):
            """A sensor trigger: a clip if there is a camera, a bare
            events.csv row if not."""
            if not self.s.recording:
                return
            if self.s.cam is not None:
                self.s.cam.request_clip(t, trigger, detail, hold)
            else:
                df.csv("events.csv", EVENT_COLUMNS, t).writerow(
                    ["%.3f" % t, iso(t), trigger, detail, "", "", "", "", "", ""])
                self.s.timeline.add_event(t, trigger)

        while not self.stop.is_set():
            try:
                with serial.Serial(a.port, a.baud, timeout=1) as ser:
                    with self._lock:
                        self._ser = ser
                    self.err = None
                    note(time.time(), "opened " + a.port)
                    self.s.say("serial: opened %s" % a.port)
                    # The box held its output while nobody listened and dumps
                    # it now; the tty echoed the first of that back to the box
                    # before pyserial went raw. For the bench tool, which
                    # reads commands, a bare newline closes that fragment on
                    # its side. The runtime reads nothing from USB, so it is
                    # sent nothing. The first line here is a fragment too.
                    if a.bench:
                        ser.write(b"\n")
                    ser.readline()
                    while not self.stop.is_set():
                        raw = ser.readline()
                        if not raw:
                            continue
                        t = time.time()
                        line = raw.decode("utf-8", "replace").strip()
                        if line.startswith("TH,"):
                            # a thermal frame: thermal.csv, never serial.log
                            mt = TH_ROW.match(line)
                            if mt and self.s.recording:
                                df.csv("thermal.csv", TH_COLUMNS, t).writerow(
                                    ["%.3f" % t, iso(t)] + thermal_summary(*mt.groups()))
                                self.th_rows += 1
                            elif not mt:
                                note(t, "# dropped malformed TH row (%d chars)" % len(line))
                            continue
                        m = GT_ROW.match(line)
                        if m:
                            t_ms, mm, why, pir, height, move, act, busy = m.groups()
                            busy = busy or ""
                        else:
                            m = BENCH_ROW.match(line)
                            if not m:
                                if line:
                                    note(t, line)
                                    if a.verbose or a.bench or line.startswith(BOX_SHOW):
                                        self.s.say("box: " + line)
                                continue
                            t_ms, mm, why, pir = m.groups()[:4]
                            height, move, act, busy = "", "", "", ""
                        t_ms = int(t_ms)
                        if last_t_ms is not None:
                            jump = t_ms - last_t_ms
                            if jump < 0 and t_ms < 60000:
                                # the box restarted: its clock begins near 0
                                self.reboots += 1
                                note(t, "# box rebooted (t_ms %d -> %d)" % (last_t_ms, t_ms))
                                self.s.say("box: REBOOTED")
                                if self.s.recording:
                                    df.csv("sense.csv", SENSE_COLUMNS, t).writerow(
                                        ["%.3f" % t, iso(t), t_ms, "", "reboot", "", "", "", "", ""])
                            elif jump < 0 or jump > 600000:
                                # a glued or truncated line (seen at open): not a row
                                note(t, "# dropped glitch row t_ms %d after %d: %s" % (t_ms, last_t_ms, line))
                                continue
                        last_t_ms = t_ms
                        self.last = (t, mm, why, pir, height, move)
                        ev = moves.feed(height, move)
                        if ev:
                            text = "desk %s: %d -> %d mm (%s)" % (
                                "UP" if ev[1] > ev[0] else "DOWN", ev[0], ev[1], ev[2])
                            note(t, "# " + text)
                            self.s.say(text)
                            if self.s.recording:
                                self.s.timeline.add_move(t, *ev)
                        # the desk starting to move: a clip that stays open while it moves
                        moving = move in ("1", "2")
                        if moving and not was_moving:
                            event(t, "desk-%s" % MOVES[move], "from %s mm" % (height or "?"),
                                  hold=lambda: self.last is not None and self.last[5] in ("1", "2"))
                        was_moving = moving
                        # the beam crossing the presence line, held --range-hold-s
                        if mm == "":
                            near = None                       # no sensor: no opinion
                        else:
                            near = 0 < int(mm) < a.present_mm
                        if near is not None:
                            if rng_cur is None:
                                rng_cur = near
                            elif near != rng_cur:
                                if rng_cand != near:
                                    rng_cand, rng_since = near, t
                                elif t - rng_since >= a.range_hold_s:
                                    rng_cur, rng_cand = near, None
                                    text = ("range: someone near (%s mm)" % mm if near else
                                            "range: nobody in the beam (%s)" % ("no echo" if mm == "0" else mm + " mm"))
                                    note(rng_since, "# " + text)
                                    self.s.say(text)
                                    event(rng_since, "range-near" if near else "range-far",
                                          "%s mm" % mm if mm != "0" else "no echo")
                            else:
                                rng_cand = None
                        # the PIR: a rise after --pir-quiet-s of quiet
                        if pir == "1":
                            if pir_last_hi is None or t - pir_last_hi >= a.pir_quiet_s:
                                quiet = "first" if pir_last_hi is None else "%.0f s quiet" % (t - pir_last_hi)
                                self.s.say("pir: motion after %s" % quiet)
                                event(t, "pir", quiet)
                            pir_last_hi = t
                        if self.s.recording:
                            df.csv("sense.csv", SENSE_COLUMNS, t).writerow(
                                ["%.3f" % t, iso(t), t_ms, mm, why, pir, height, move, act, busy])
                            self.s.timeline.add_sense(t, mm, pir, height)
                            self.rows += 1
                            if self.rows % 25 == 0:
                                df.flush()
            except Exception as e:
                self.err = str(e)
                note(time.time(), "serial error: %s — retrying in 3 s" % e)
                self.s.say("serial: %s — retrying in 3 s" % e)
                self.stop.wait(3)
            finally:
                with self._lock:
                    self._ser = None
        df.close()


# ---- the camera side ---------------------------------------------------------------

class Detector:
    """A person detector over a webcam. Lazy imports so --no-cam needs
    neither OpenCV nor ultralytics installed."""

    def __init__(self, cam, model, imgsz, conf):
        import cv2
        from ultralytics import YOLO
        self.cv2 = cv2
        self.cam = cam
        self.cap = None
        self.model = YOLO(model)          # downloads the weights the first time
        self.imgsz, self.conf = imgsz, conf

    def open(self):
        """Open the camera and let auto-exposure settle: the first frames
        after opening are blown out (seen 2026-09-29: pure white)."""
        self.cap = self.cv2.VideoCapture(self.cam)
        if not self.cap.isOpened():
            self.cap = None
            raise RuntimeError("cannot open camera %r (ls /dev/video*)" % self.cam)
        t0 = time.time()
        while time.time() - t0 < 2.0:
            self.cap.read()

    def close(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def frame(self):
        if self.cap is None:
            self.open()
        ok, img = self.cap.read()
        return img if ok else None

    def people(self, img):
        """[(conf, x0, y0, x1, y1)] as fractions of the frame, largest first."""
        h, w = img.shape[:2]
        res = self.model.predict(img, classes=[0], imgsz=self.imgsz, conf=self.conf, verbose=False)[0]
        out = []
        for b in res.boxes:
            x0, y0, x1, y1 = b.xyxy[0].tolist()
            out.append((float(b.conf[0]), x0 / w, y0 / h, x1 / w, y1 / h))
        out.sort(key=lambda p: (p[3] - p[1]) * (p[4] - p[2]), reverse=True)
        return out

    def save(self, img, path):
        self.cv2.imwrite(path, img, [self.cv2.IMWRITE_JPEG_QUALITY, 80])


class Camera(threading.Thread):
    """One labelled frame per second while the session records. Frames go
    to disk only as CLIPS, --clip-s seconds before and after a trigger:
    the camera's own change of state (none / near / desk, held two
    frames), or one of the sensors' (request_clip(), from the serial
    thread). When the clip closes, each trigger in it is judged against
    the other side — did the camera see what the sensor claimed, and the
    other way round — and that verdict goes to events.csv."""

    def __init__(self, session):
        super().__init__(daemon=True)
        self.s = session
        a = session.a
        cam = int(a.cam) if a.cam.isdigit() else a.cam
        self.det = Detector(cam, a.model, a.imgsz, a.conf)
        self._setup()

    def _setup(self):
        a = self.s.a
        self.region = tuple(float(v) for v in a.region.split(","))
        self.frames = 0
        self.clips = 0
        self.disagreements = 0
        self.state = "none"             # confirmed
        self.n_near = self.n_far = 0
        self.last_t = None
        self.requests = collections.deque()   # (t, trigger, detail, hold) from other threads
        self.stop = threading.Event()
        self.snap = threading.Event()
        self.err = None

    def request_clip(self, t, trigger, detail, hold=None):
        """From any thread: a clip around t. hold() True keeps it open
        (a desk move in progress), up to CLIP_MAX_S."""
        self.requests.append((t, trigger, detail, hold))

    def classify(self, ppl):
        """(state, n_near, n_far, the box that decided it or None)."""
        a = self.s.a
        rx0, ry0, rx1, ry1 = self.region
        near, far, at_desk = [], 0, None
        for p in ppl:
            conf, x0, y0, x1, y1 = p
            if y1 - y0 < a.min_h:
                far += 1
                continue
            near.append(p)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if at_desk is None and rx0 <= cx <= rx1 and ry0 <= cy <= ry1 and (x1 - x0) >= a.min_w:
                at_desk = p
        state = "desk" if at_desk else "near" if near else "none"
        return state, len(near), far, (at_desk or (near[0] if near else None))

    @staticmethod
    def clip_name(ev_t, trigger):
        return "%s_%s" % (datetime.fromtimestamp(ev_t).strftime("%H%M%S"), trigger)

    def _caption(self, img, text):
        cv2 = self.det.cv2
        cv2.rectangle(img, (0, 0), (img.shape[1], 18), (0, 0, 0), -1)
        cv2.putText(img, text, (4, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1)
        return img

    def _write_clip(self, df, clip):
        """Loose frames named by their offset from the first trigger, plus
        one contact sheet (at most eight tiles, evenly picked)."""
        cv2 = self.det.cv2
        import numpy as np
        ev_t = clip["t"]
        d = df.path(ev_t, "clips", clip["name"])
        os.makedirs(d, exist_ok=True)
        frames = clip["frames"]
        step = max(1, (len(frames) + 7) // 8)
        tiles = []
        for i, fr in enumerate(frames):
            off = fr[0] - ev_t
            with open(os.path.join(d, "t%+06.1fs.jpg" % off), "wb") as f:
                f.write(fr[1])
            if i % step == 0 or i == len(frames) - 1:
                img = cv2.imdecode(np.frombuffer(fr[1], np.uint8), cv2.IMREAD_COLOR)
                if img is not None:
                    tiles.append(self._caption(cv2.resize(img, (320, 240)), "%+.0f s  %s" % (off, fr[2])))
        if tiles:
            cv2.imwrite(os.path.join(d, "sheet.jpg"), cv2.hconcat(tiles), [cv2.IMWRITE_JPEG_QUALITY, 80])
        return "clips/" + clip["name"]

    @staticmethod
    def verdict(trigger, frames):
        """One side against the other, over the clip's frames
        (t, jpg, caption, cam_state, range_near, pir_high). '' when the
        trigger has no counterpart to disagree with."""
        if not frames:
            return ""
        seen = set(f[3] for f in frames)
        last_cam = frames[-1][3]
        rng_any = any(f[4] for f in frames)
        rng_last = frames[-1][4]
        pir_any = any(f[5] for f in frames)
        someone = bool(seen & {"near", "desk"})
        if trigger in ("cam-none-near", "cam-none-desk"):
            return "agree" if (rng_any or pir_any) else "DISAGREE: the sensors saw nothing"
        if trigger in ("cam-near-none", "cam-desk-none"):
            return "agree" if not rng_last else "DISAGREE: the beam still reads someone"
        if trigger == "range-near":
            return "agree" if someone else "DISAGREE: the camera saw nobody near"
        if trigger == "range-far":
            return "agree" if last_cam == "none" else "DISAGREE: the camera still sees someone"
        if trigger == "pir":
            return "agree" if someone else "DISAGREE: the camera saw nobody near"
        if trigger.startswith("desk-"):
            who = "mine" if trigger.endswith("mine") else "theirs"
            if "desk" in seen:
                return ("DISAGREE: someone AT the desk during OUR move" if who == "mine"
                        else "someone at the desk (their own hand)")
            return "nobody at the desk" if who == "mine" else "the desk moved with nobody at it"
        return ""

    def _open_or_merge(self, clip, ring, t, req_t, trigger, detail, hold):
        a = self.s.a
        if clip is None:
            pre = [f for f in ring if req_t - a.clip_s - 0.5 / a.fps <= f[0] <= t]
            clip = {"t": req_t, "name": self.clip_name(req_t, trigger), "frames": pre,
                    "until": req_t + a.clip_s + 0.5 / a.fps, "triggers": [], "hold": None}
        clip["triggers"].append((req_t, trigger, detail))
        clip["until"] = max(clip["until"], req_t + a.clip_s + 0.5 / a.fps)
        if hold is not None:
            clip["hold"] = hold
        return clip

    def _close(self, df, clip):
        rel = self._write_clip(df, clip)
        self.clips += 1
        bad = 0
        for req_t, trigger, detail in clip["triggers"]:
            v = self.verdict(trigger, clip["frames"])
            if v.startswith("DISAGREE"):
                bad += 1
            s = self.s.ser.last
            df.csv("events.csv", EVENT_COLUMNS, req_t).writerow(
                ["%.3f" % req_t, iso(req_t), trigger, detail, v, rel, self.state,
                 "" if s is None else s[1], "" if s is None else s[3], "" if s is None else s[4]])
            self.s.timeline.add_event(req_t, trigger, v.startswith("DISAGREE"))
            self.s.say("clip %s: %s%s" % (rel, trigger, ("  —  " + v) if v else ""))
        self.disagreements += bad
        df.flush()

    def run(self):
        a = self.s.a
        cv2 = self.det.cv2
        period = 1.0 / a.fps
        df = DayFiles(self.s.base)
        ring = collections.deque(maxlen=int(a.clip_s * a.fps) + 4)   # (t, jpg, caption, state, rng_near, pir)
        pending = None                  # (state, since_t, count): a change not yet confirmed
        clip = None
        t_next = time.time()
        was_recording = False
        while not self.stop.is_set():
            now = time.time()
            if not self.s.recording and not self.snap.is_set():
                if was_recording:
                    self.det.close()        # the lens rests overnight
                    if clip is not None:
                        self._close(df, clip)
                        clip = None
                    df.flush()
                    was_recording = False
                    ring.clear()
                    pending = None
                self.requests.clear()
                self.stop.wait(1.0)
                t_next = time.time()
                continue
            if now < t_next:
                self.stop.wait(min(0.05, t_next - now))
                continue
            t_next += period
            try:
                img = self.det.frame()
            except Exception as e:
                self.err = str(e)
                self.s.say("camera: %s — retrying in 5 s" % e)
                self.stop.wait(5)
                continue
            if img is None:
                self.err = "no frame"
                self.stop.wait(1)
                continue
            self.err = None
            was_recording = True
            t = time.time()
            ppl = self.det.people(img)
            state, n_near, n_far, box = self.classify(ppl)
            n = len(ppl)
            at_desk = int(state == "desk")
            if box:
                conf, x0, y0, x1, y1 = box
                row = ["%.3f" % t, iso(t), n, "%.2f" % conf, "%.3f" % x0, "%.3f" % y0,
                       "%.3f" % x1, "%.3f" % y1, "%.3f" % (x1 - x0), "%.3f" % (y1 - y0), at_desk,
                       n_near, n_far, state]
            else:
                row = ["%.3f" % t, iso(t), n, "", "", "", "", "", "", "", 0, n_near, n_far, state]
            df.csv("labels.csv", LABEL_COLUMNS, t).writerow(row)
            self.s.timeline.add_label(t, state)
            self.frames += 1
            if self.frames % 10 == 0:
                df.flush()

            # the ring: every frame as JPEG, with what the sensors said then
            s = self.s.ser.last
            fresh = s is not None and t - s[0] <= 2
            rng_near = bool(fresh and s[1] and 0 < int(s[1]) < a.present_mm)
            pir_hi = bool(fresh and s[3] == "1")
            sens = "range %s pir %s desk %s" % (s[1] or "-", s[3] or "-", s[4] or "-") if fresh else ""
            ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
            cap = "%s  cam %s (%d near, %d far)  %s" % (hhmm(t), state, n_near, n_far, sens)
            if ok:
                ring.append((t, jpg.tobytes(), cap, state, rng_near, pir_hi))
                if clip is not None and (not clip["frames"] or t > clip["frames"][-1][0]):
                    clip["frames"].append(ring[-1])

            # the camera's own trigger: a change of state held for two frames
            if state != self.state:
                if pending and pending[0] == state:
                    pending = (state, pending[1], pending[2] + 1)
                else:
                    pending = (state, t, 1)
                if pending[2] >= 2:
                    frm, to, ev_t = self.state, state, pending[1]
                    self.state = state
                    pending = None
                    self.s.say("camera: %s -> %s%s" % (frm, to, "   (%s)" % sens if sens else ""))
                    clip = self._open_or_merge(clip, ring, t, ev_t, "cam-%s-%s" % (frm, to),
                                               "%d near, %d far" % (n_near, n_far), None)
            else:
                pending = None

            # the sensors' triggers, handed over by the serial thread
            while self.requests:
                req_t, trigger, detail, hold = self.requests.popleft()
                clip = self._open_or_merge(clip, ring, t, req_t, trigger, detail, hold)

            if clip is not None:
                if clip["hold"] is not None and t < clip["t"] + CLIP_MAX_S:
                    try:
                        if clip["hold"]():
                            clip["until"] = max(clip["until"], t + a.clip_s)
                        else:
                            clip["hold"] = None
                    except Exception:
                        clip["hold"] = None
                if t >= clip["until"] or t >= clip["t"] + CLIP_MAX_S:
                    self._close(df, clip)
                    clip = None

            if self.snap.is_set():
                self.snap.clear()
                path = df.path(t, "clips", "%s_snap.jpg" % datetime.fromtimestamp(t).strftime("%H%M%S"))
                with open(path, "wb") as f:
                    f.write(ring[-1][1])
                self.s.say("snap: %s — saved %s" % (cap, os.path.basename(path)))

            self.n_near, self.n_far, self.last_t = n_near, n_far, t
        if clip is not None:
            self._close(df, clip)
        df.close()



# ---- the hands: keyboard and mouse activity on this machine -----------------------

INPUT_COLUMNS = ["host_t", "iso", "keys", "buttons", "motion"]
XI_EVENT = re.compile(r"^EVENT type (13|15|17) \(")   # RawKeyPress, RawButtonPress, RawMotion


class InputLogger(threading.Thread):
    """How busy the hands are, as ground truth for the box's busy sense:
    per second, how many key presses, mouse button presses (clicks and
    wheel steps) and raw motion events this machine's X server saw.

    PRIVACY: it reads only the EVENT TYPE line of `xinput test-xi2 --root`
    and never parses the detail (the key code), so nothing typed can be
    reconstructed from input.csv — only that a key went down, and when.
    Needs an X11 session (DISPLAY); the keyboard and mouse must be the ones
    at the desk."""

    def __init__(self, session):
        super().__init__(daemon=True)
        self.s = session
        self.rows = 0
        self.err = None
        self.stop = threading.Event()
        self._proc = None

    def run(self):
        import subprocess
        df = DayFiles(self.s.base)
        env = dict(os.environ)
        env.setdefault("DISPLAY", ":0")
        counts = [0, 0, 0]
        sec = int(time.time())
        while not self.stop.is_set():
            try:
                self._proc = subprocess.Popen(["stdbuf", "-oL", "xinput", "test-xi2", "--root"],
                                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                              env=env, text=True)
                self.err = None
                for line in self._proc.stdout:
                    if self.stop.is_set():
                        break
                    now = time.time()
                    if int(now) != sec:
                        if self.s.recording and any(counts):
                            df.csv("input.csv", INPUT_COLUMNS, sec).writerow(
                                ["%d" % sec, iso(sec)] + counts)
                            self.rows += 1
                            if self.rows % 30 == 0:
                                df.flush()
                        counts = [0, 0, 0]
                        sec = int(now)
                    m = XI_EVENT.match(line)
                    if m:
                        counts[{"13": 0, "15": 1, "17": 2}[m.group(1)]] += 1
                    # every other line (device, detail = the key code, ...) is dropped unread
                self.err = "xinput exited"
            except Exception as e:
                self.err = str(e)
            self.stop.wait(5)
        df.close()

    def close(self):
        self.stop.set()
        if self._proc:
            self._proc.terminate()


# ---- the session: both threads, the clock, the office hours ------------------------

class Session:
    def __init__(self, args, say):
        self.a = args
        self._say = say
        self.base = os.path.abspath(args.out or os.path.join(LOGS, "gt"))
        os.makedirs(self.base, exist_ok=True)
        h0, h1 = args.hours.split("-")
        self.h0, self.h1 = int(h0), int(h1)
        self.timeline = Timeline(self.h0, self.h1, args.present_mm)
        self.recording = False
        self.override = None            # /rec on|off until the next boundary
        self._hours_now = None
        self.ser = SerialLogger(self)
        self.cam = None if args.no_cam else Camera(self)
        self.inp = None if args.no_input else InputLogger(self)
        self._clock = threading.Thread(target=self._clock_loop, daemon=True)
        self._stop = threading.Event()

    def say(self, text):
        self._say("%s  %s" % (hhmm(time.time()), text))

    def today_dir(self):
        return os.path.join(self.base, day_str(time.time()))

    def in_hours(self, t=None):
        h = datetime.fromtimestamp(t or time.time()).hour
        return self.h0 <= h < self.h1

    def start(self):
        n = self.timeline.load(self.today_dir())
        self.say("writing to %s%s" % (
            self.today_dir(), " — %d rows of today reloaded into the graph" % n if n else ""))
        self.say("USB serial %s only%s; office hours %02d:00-%02d:00" % (
            self.a.port, " + camera %s" % self.a.cam if self.cam else ", no camera", self.h0, self.h1))
        self.ser.start()
        if self.cam:
            self.cam.start()
        if self.inp:
            self.inp.start()
        self._clock.start()

    def _clock_loop(self):
        first = True
        while not self._stop.is_set():
            now = self.in_hours()
            if self._hours_now is not None and now != self._hours_now:
                self.override = None        # a boundary ends any override
            self._hours_now = now
            want = now if self.override is None else self.override
            if first or want != self.recording:
                self._set_recording(want)
                first = False
            self._stop.wait(5)

    def _set_recording(self, on):
        self.recording = on
        self.say("recording %s (%s)" % (
            "ON" if on else "OFF",
            "override" if self.override is not None else
            "office hours" if on else "outside office hours"))
        if self.a.bench:
            for _ in range(20):             # let the serial thread open first
                if self.ser._ser is not None:
                    break
                time.sleep(0.25)
            # auto: the bench tool lights its screen only while someone is there
            self.send("display auto" if on else "display off")

    def send(self, cmd):
        if not self.a.bench:
            self.say("not sent: the runtime reads nothing from USB. "
                     "(--bench if the box runs tools/sense_viz.py)")
        elif self.ser.send(cmd):
            self._say("> " + cmd)
        else:
            self.say("serial not open, not sent: " + cmd)

    def local(self, cmd):
        """A slash command. Returns False for /quit."""
        parts = cmd[1:].split()
        what = parts[0] if parts else ""
        arg = parts[1] if len(parts) > 1 else ""
        if what == "quit":
            return False
        if what == "rec" and arg in ("on", "off"):
            self.override = arg == "on"
            if self.override != self.recording:
                self._set_recording(self.override)
            else:
                self.say("recording already %s" % arg.upper())
        elif what == "snap":
            if self.cam:
                self.cam.snap.set()
            else:
                self.say("no camera")
        elif what == "help":
            self._say(LOCAL_HELP)
            if self.a.bench:
                self._say(BENCH_HELP)
        else:
            self.say("? %s — /help" % cmd)
        return True

    def status(self):
        t = time.time()
        s = self.ser.last
        stale = s is None or t - s[0] > 2
        if stale:
            box = "box: no rows" + (" [%s]" % self.ser.err if self.ser.err else "")
        else:
            box = "range %s mm  pir %s" % (s[1] or "-", s[3] or "-")
            if s[4]:
                box += "  desk %d cm%s" % (round(int(s[4]) / 10), "" if s[5] in ("", "0")
                                          else " moving (%s)" % MOVES[s[5]])
        parts = ["● REC" if self.recording else "○ not recording", box]
        if self.cam:
            if self.cam.last_t and t - self.cam.last_t < 3:
                parts.append("camera: %s%s" % (
                    {"none": "nobody near", "near": "someone near", "desk": "AT DESK"}[self.cam.state],
                    " (+%d far)" % self.cam.n_far if self.cam.n_far else ""))
            elif self.recording:
                parts.append("camera: -" + (" [%s]" % self.cam.err if self.cam.err else ""))
        parts.append("rows %d" % self.ser.rows)
        if self.ser.th_rows:
            parts.append("thermal %d" % self.ser.th_rows)
        if self.inp:
            parts.append("input %d" % self.inp.rows + (" [%s]" % self.inp.err if self.inp.err else ""))
        if self.cam:
            parts.append("frames %d  clips %d%s" % (self.cam.frames, self.cam.clips,
                         "  DISAGREE %d" % self.cam.disagreements if self.cam.disagreements else ""))
        if self.ser.reboots:
            parts.append("box reboots %d" % self.ser.reboots)
        return "  |  ".join(parts)

    def stop(self):
        self._stop.set()
        self.ser.stop.set()
        if self.cam:
            self.cam.stop.set()
            if self.cam.is_alive():
                self.cam.join(timeout=5)
        if self.inp:
            self.inp.close()
            if self.inp.is_alive():
                self.inp.join(timeout=3)
        if self.ser.is_alive():
            self.ser.join(timeout=3)        # lets its files close, or the tail is lost


# ---- the screen --------------------------------------------------------------------

def make_app(args):
    """The Textual app, not yet running (tests drive it with run_test())."""
    from textual.app import App
    from textual.widgets import Input, RichLog, Static

    class GroundTruthApp(App):
        CSS = """
        #status { dock: top; height: 1; background: $surface; padding: 0 1; }
        #day { height: %d; border: solid $primary; padding: 0 1; }
        #log { height: 1fr; border: solid $surface-lighten-2; }
        #input { dock: bottom; }
        """ % (Timeline.ROWS + 9)
        BINDINGS = [("ctrl+c", "quit", "Quit"), ("ctrl+q", "quit", "Quit")]

        def __init__(self):
            super().__init__()
            self.session = Session(args, self._say)
            self._pending = []
            self._history = []
            self._hist_i = -1
            self.status_text = ""

        def _say(self, text):
            """From any thread. Textual insists cross-thread calls come from
            another thread, and the session's first lines come from ours."""
            if not self.is_running:
                self._pending.append(text)
            elif threading.get_ident() == self._ui_thread:
                self._append(text)
            else:
                self.call_from_thread(self._append, text)

        def _append(self, text):
            self.query_one("#log", RichLog).write(text)

        def compose(self):
            yield Static("starting", id="status")
            yield Static("", id="day")
            yield RichLog(id="log", highlight=False, markup=False, wrap=True)
            yield Input(placeholder=LOCAL_HELP + ("   " + BENCH_HELP if args.bench else ""), id="input")

        def on_mount(self):
            self._ui_thread = threading.get_ident()
            for t in self._pending:
                self._append(t)
            self._pending = []
            self.session.start()
            self._tick()
            self.set_interval(1.0, self._tick)
            self.query_one("#input", Input).focus()

        def _tick(self):
            self.status_text = "ground truth  |  " + self.session.status()
            self.query_one("#status", Static).update(self.status_text)
            day = self.query_one("#day", Static)
            width = day.size.width or (self.size.width - 4)
            day.update(self.session.timeline.render(width))

        def on_input_submitted(self, event):
            line = event.value.strip()
            event.input.clear()
            if not line:
                return
            self._history.append(line)
            self._hist_i = -1
            if line.startswith("/"):
                if not self.session.local(line):
                    self.exit()
            else:
                self.session.send(line)

        def on_key(self, event):
            if event.key not in ("up", "down") or not self._history:
                return
            inp = self.query_one("#input", Input)
            if event.key == "up":
                self._hist_i = min(len(self._history) - 1, self._hist_i + 1) if self._hist_i >= 0 else 0
            else:
                self._hist_i = max(-1, self._hist_i - 1)
            inp.value = "" if self._hist_i < 0 else self._history[-1 - self._hist_i]
            inp.cursor_position = len(inp.value)
            event.prevent_default()

        def action_quit(self):
            self.exit()

    return GroundTruthApp()


def run_tui(args):
    app = make_app(args)
    try:
        app.run()
    finally:
        app.session.stop()
        print("stopped: %d serial rows, %d frames labelled, in %s" % (
            app.session.ser.rows, app.session.cam.frames if app.session.cam else 0,
            app.session.today_dir()))


def run_headless(args):
    lock = threading.Lock()

    def say(text):
        with lock:
            print(text, flush=True)

    s = Session(args, say)
    s.start()
    t_start = time.time()
    t_status = 0
    try:
        while True:
            if args.seconds and time.time() - t_start >= args.seconds:
                break
            if time.time() - t_status >= (10 if s.recording else 300):
                t_status = time.time()
                say("%s  %s" % (hhmm(t_status), s.status()))
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        s.stop()
        say("stopped: %d serial rows, %d frames labelled, in %s" % (
            s.ser.rows, s.cam.frames if s.cam else 0, s.today_dir()))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyACM0", help="the box's USB serial port")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--cam", default="0", help="OpenCV camera index or /dev/videoN")
    ap.add_argument("--no-cam", action="store_true", help="the box only, no webcam")
    ap.add_argument("--no-input", action="store_true",
                    help="do not log keyboard/mouse activity (input.csv: counts only, never keys)")
    ap.add_argument("--fps", type=float, default=1.0, help="frames labelled per second")
    ap.add_argument("--model", default=os.path.join(LOGS, "yolov8n.pt"),
                    help="weights; downloaded there on first use (logs/ is gitignored)")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--conf", type=float, default=0.4)
    ap.add_argument("--region", default="0,0,1,1",
                    help="x0,y0,x1,y1 as fractions of the frame: a person whose box "
                         "centre is inside (and is wide enough, --min-w) counts as at_desk")
    ap.add_argument("--min-w", type=float, default=0.35,
                    help="at_desk also needs the box this wide (fraction of the frame). "
                         "The camera rides on the desk facing the chair: a person at the "
                         "desk spans ~0.7 of the width (2026-09-29), one across the room "
                         "~0.15, whatever their position on screen")
    ap.add_argument("--min-h", type=float, default=0.3,
                    help="a box shorter than this (fraction of the frame) is a far person: "
                         "counted in n_far, never a trigger. The far end of the lab is under 0.2")
    ap.add_argument("--clip-s", type=float, default=2.0,
                    help="seconds of frames kept before and after a trigger")
    ap.add_argument("--range-hold-s", type=float, default=2.0,
                    help="the beam must stay across the presence line this long to count as a trigger")
    ap.add_argument("--pir-quiet-s", type=float, default=30.0,
                    help="a PIR rise is a trigger only after this long without one")
    ap.add_argument("--hours", default="8-17",
                    help="record only between these hours (host clock, 24 h, end exclusive), "
                         "and the span of the graph; 0-24 for always")
    ap.add_argument("--present-mm", type=int, default=1000,
                    help="the graph's range row: the beam counts as 'someone near' below this")
    ap.add_argument("--verbose", action="store_true",
                    help="show every line the box prints (its WiFi and spine chatter too), "
                         "not just its hardware lines; all of it is in serial.log either way")
    ap.add_argument("--bench", action="store_true",
                    help="the box runs tools/sense_viz.py, not the runtime: the prompt's "
                         "commands are sent to it, and `display off` / `display auto` at "
                         "the office-hour boundaries. The runtime reads nothing from USB")
    ap.add_argument("--headless", action="store_true", help="plain stdout, no screen (for nohup)")
    ap.add_argument("--out", default=None, help="base output dir (default logs/gt); a directory per day inside")
    ap.add_argument("--seconds", type=float, default=0, help="headless only: stop after this long")
    a = ap.parse_args()
    if a.headless:
        run_headless(a)
    else:
        run_tui(a)


if __name__ == "__main__":
    main()
