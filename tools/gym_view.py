"""gym_view.py — watch and hear a simulated hand play the pebble's secret game.

A window with the pebble as a 3D box, the sounds the instinct makes, a few
buttons to try behaviours and sliders for what kind of hand it is. No model,
no device, no cost: the instinct code runs for real on the simulated body.

    .venv/bin/python tools/gym_view.py creatures/pebble/secret_trace
    .venv/bin/python tools/gym_view.py creatures/pebble/secret_trace \
        --instinct creatures/pebble/secret_trace/logs/<session>/instinct/<v>.py

The hand (class Hand) moves continuously, unlike the menu player in gym.py:
    pose     it steers the pebble towards a target "which way is up"
    spin     it turns the pebble about the vertical (a dial twist, a twirl);
             a wrist cannot go on forever, so it regrips every ~300 degrees
    rock     it rocks the pebble back and forth about one of its axes
    shake    it moves the pebble through space (reaches the accelerometer)
    wobble   unintended movement on top of everything
"Search" nudges pose, spin and rock a little at a time and keeps what sounds
warmer; the "follow hint" slider sets how often it obeys the ticks.
"""
import argparse
import asyncio
import math
import os
import random
import sys
from array import array
from collections import deque
from types import SimpleNamespace

import pygame

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gym as G                                                   # noqa: E402

SR = 22050
W, H = 1120, 700
BG, FG, DIM, HOT, COOL = (24, 26, 30), (225, 225, 220), (120, 124, 130), \
    (240, 150, 60), (90, 150, 230)


class Quit(BaseException):
    pass


# ── sound: the notes the instinct plays, as simple tones ───────────────────
class Sound:
    def __init__(self):
        pygame.mixer.set_num_channels(24)
        self.cache, self.on = {}, True

    def note(self, ch, n, ms, vel):
        if not self.on or ms > 5000:          # the held pad is left out
            return
        tick = ch == 2
        ms = 70 if tick else max(150, min(1200, ms))
        key = (n, ms, tick)
        snd = self.cache.get(key)
        if snd is None:
            f = 440.0 * 2 ** ((n - 69) / 12.0)
            buf = array("h")
            for i in range(int(SR * ms / 1000)):
                t = i / SR
                env = min(1.0, i / 30.0) * math.exp(-t * (55.0 if tick else 3.5))
                v = math.sin(G.TWO_PI * f * t)
                if tick:                       # a woodblock is not a pure tone
                    v = 0.6 * v + 0.4 * math.sin(G.TWO_PI * 2.7 * f * t)
                buf.append(int(11000 * env * v))
            snd = self.cache[key] = pygame.mixer.Sound(buffer=buf.tobytes())
        snd.set_volume(min(1.0, 0.35 + vel / 200.0))
        snd.play()


# ── the hand ───────────────────────────────────────────────────────────────
class Hand:
    def __init__(self, world):
        self.w = world
        self.rng = random.Random(7)
        self.speed, self.wobble, self.follow, self.patience = 150.0, 3.0, 0.85, 90.0
        self.mode = "table"
        self.target = (0.0, 0.0, 1.0)
        self.sv, self.sr, self.ra, self.per = 0.0, 0.0, (1.0, 0.0, 0.0), 1.0
        self.best, self.best_w, self.heard = None, 0.0, None
        self.next_eval, self.silent, self.turned, self.pause_to = 0.0, 0, 0.0, 0.0
        self.t_pick, self.flip_to, self.found_t = 0.0, 0.0, None
        self.say = "on the table"

    # -- buttons ------------------------------------------------------------
    def pick_up(self, mode):
        w = self.w
        if not w.in_hand:
            w.in_hand, self.t_pick, self.flip_to = True, w.t, w.t + 1.0
            self.found_t, self.best, self.best_w, self.silent = None, None, 0.0, 0
            self.target, self.sv, self.sr = (0.0, 0.0, 1.0), 0.0, 0.0
            self.next_eval = w.t + 2.5
        self.mode = mode
        s = self.speed
        if mode == "still":
            self.target, self.sv, self.sr = w.up, 0.0, 0.0
        elif mode == "spin":
            self.target, self.sv, self.sr = w.up, 0.5 * s, 0.0
        elif mode == "rock":
            self.target, self.sv, self.sr = w.up, 0.0, 0.5 * s
        self.say = mode

    def put_down(self):
        if self.w.in_hand:
            self.mode, self.sv, self.sr = "putdown", 0.0, 0.0
            up = self.w.up                     # onto the nearest face
            self.target = max(G.FACES.values(), key=lambda f: G.dot(f, up))
            self.say = "putting it down"

    def found(self):
        self.found_t = self.w.t
        self.say = "found!"

    # -- search: nudge, listen, keep what is warmer ---------------------------
    def _listen(self):
        t = self.w.t
        heard = [n for n in self.w.notes if n[0] >= t - 1.5]
        ticks = [n for n in heard if n[1] == 2]
        recent = [n for n in ticks if n[0] >= t - 0.6] or ticks[-1:]
        if recent:
            p = sum((n[2] - 60) / 24.0 for n in recent) / len(recent)
            return max(0.0, min(1.0, p))
        if any(n[1] != 2 and n[3] < 2000 and n[0] >= t - 1.0 for n in heard):
            return "on"
        return None

    def _search(self):
        w, r = self.w, self.rng
        if w.t < self.next_eval:
            return
        self.next_eval = w.t + 1.0
        wv = self._listen()
        if wv == "on":
            self.say = "the notes climb: keep doing exactly this"
            return
        if wv is None:
            self.silent += 1
            self.heard = None
            if self.silent >= 4:
                self.say = "no hint: just playing"
                self._nudge(0.3)
            return
        self.silent, self.heard = 0, wv
        cur = (self.target, self.sv, self.sr, self.ra, self.per)
        if cur == self.best:                   # back on the best: hear it again
            self.best_w, verdict = wv, "holding the best"
        elif self.best is None or wv > self.best_w + 0.01:
            self.best, self.best_w, verdict = cur, wv, "warmer, keep"
        elif r.random() < self.follow:
            # go back and stay there a moment before trying something else
            self.target, self.sv, self.sr, self.ra, self.per = self.best
            self.next_eval = w.t + 2.2
            self.say = "not warmer: back to the best, hold it"
            return
        else:
            self.best, self.best_w, verdict = cur, wv, "not warmer, on anyway"
        self.say = "{} | try: {}".format(verdict, self._nudge(wv))

    def _nudge(self, wv):
        """Change ONE thing a little; the colder it sounds the bigger."""
        r, s = self.rng, self.speed
        cold = 1.0 - wv
        dim = r.choices(("pose", "spin", "rock", "axis", "tempo"),
                        (4, 2, 2, 1, 0.5))[0]
        if dim == "pose":
            if r.random() < 0.5 * cold:        # a whole other face
                self.target = r.choice(list(G.FACES.values()))
                return "another face"
            ang = r.uniform(0.3, 1.0) * (8.0 + 70.0 * cold)
            ax = G.unit((r.gauss(0, 1), r.gauss(0, 1), r.gauss(0, 1)))
            self.target = G.unit(G.rotate(self.target, ax, ang * G.DEG))
            return "tilt {:.0f} deg".format(ang)
        if dim == "spin":
            if self.sv and r.random() < 0.3:
                self.sv = 0.0
                return "stop turning"
            self.sv = max(-s, min(s, self.sv + r.gauss(0, (0.15 + 0.3 * cold) * s)))
            return "turn at {:.0f} dps".format(self.sv)
        if dim == "rock":
            if self.sr and r.random() < 0.3:
                self.sr = 0.0
                return "stop rocking"
            self.sr = max(0.0, min(s, abs(self.sr + r.gauss(0, (0.15 + 0.3 * cold) * s))))
            return "rock at {:.0f} dps".format(self.sr)
        if dim == "axis":
            self.ra = r.choice(list(G.AXES.values()))
            return "rock about " + "xyz"[self.ra.index(1)]
        self.per = r.choice(G.PERIODS)
        return "rock every {:.1f} s".format(self.per)

    # -- one 10 ms tick: the body rates the hand produces -------------------
    def tick(self):
        w, r = self.w, self.rng
        t = w.t
        w.lin = (0.0, 0.0, 0.0)
        if not w.in_hand:
            return (0.0, 0.0, 0.0)
        if t < self.flip_to:                   # the pick-up itself
            return (130.0, 20.0, 0.0)
        if self.mode == "search":
            if self.found_t is not None:
                if t - self.found_t > 4.0:
                    self.put_down()
            elif t - self.t_pick > self.patience:
                self.say = "gives up"
                self.put_down()
            else:
                self._search()
        elif self.mode == "tumble" and t >= self.next_eval:
            self.next_eval = t + 1.5
            self.say = "tumble | " + self._nudge(0.0)
        v = [0.0, 0.0, 0.0]
        # steer the pose
        err = G.angle_deg(w.up, self.target)
        if err > 1.0:
            n = G.cross(w.up, self.target)
            if G.norm(n) < 1e-3:
                n = G.cross(w.up, (1, 0, 0) if abs(w.up[0]) < 0.9 else (0, 1, 0))
            n = G.unit(n)
            k = min(max(self.speed, 60.0), 5.0 * err)
            v = [-k * n[0], -k * n[1], -k * n[2]]
        elif self.mode == "putdown":
            w.in_hand, self.mode, self.say = False, "table", "on the table"
            return (0.0, 0.0, 0.0)
        # turn about the vertical, regripping like a wrist must
        if self.sv and t >= self.pause_to:
            self.turned += abs(self.sv) * G.BODY_DT
            if self.turned > 300.0:
                self.turned, self.pause_to = 0.0, t + 0.4
            for i in range(3):
                v[i] += self.sv * w.up[i]
        # rock about a body axis
        if self.sr:
            k = self.sr * 1.571 * math.sin(G.TWO_PI * t / self.per)
            for i in range(3):
                v[i] += k * self.ra[i]
        wb = self.wobble
        if self.mode == "shake":               # through space, not only turning
            a = 1.6 * math.sin(G.TWO_PI * 4.0 * t)
            w.lin = (a * 0.3, a, 0.0)
            wb += 35.0
        if wb:
            v[0] += wb * math.sin(G.TWO_PI * 1.3 * t) + r.gauss(0, wb * 0.2)
            v[1] += wb * math.sin(G.TWO_PI * 0.9 * t + 1.0) + r.gauss(0, wb * 0.2)
            v[2] += wb * math.sin(G.TWO_PI * 1.7 * t + 2.0) + r.gauss(0, wb * 0.2)
        return tuple(v)


# ── the gym, driven by the window instead of a script ──────────────────────
class ViewGym(G.Gym):
    def __init__(self, creature_dir, view):
        super().__init__(SimpleNamespace(seed=1, person="follower",
                                         verbose=False), creature_dir)
        self.hand, self.view, self.k = Hand(self.world), view, 0
        self.lines, self.secret, self.finds = deque(maxlen=7), "-", []

    def send(self, msg):
        line = G.typed(msg)
        if "INTENT secret" in line:
            self.secret = line.split("ACTION", 1)[1].split(" @")[0].strip()
        if "OUTCOME" in line and "found" in line and "not found" not in line:
            self.hand.found()
            self.finds.append(line.split("OUTCOME", 1)[1].strip()[:40])
        self.emit(line)

    def emit(self, line):
        if not line.startswith(("STAT:", "MEM:")):
            self.lines.append("{:6.0f}s  {}".format(self.world.t, line))

    def body_tick(self):
        w = self.world
        w.step(self.hand.tick(), G.BODY_DT)
        if len(w.notes) > 2000:
            del w.notes[:1000]
        ev = self.rest.update(w.accel(), w.w, w.t)
        if ev is not None:
            if ev[0] == "handled":
                self.emit("EPISODE: picked up")
            elif ev[0] == "bump":
                self.emit("EPISODE: a bump, {:.0f}s".format(ev[2]))
            else:
                self.emit("EPISODE: #{} ends, {:.0f}s handled".format(
                    ev[2]["n"], ev[2]["dur_s"]))
        self.k += 1
        if self.k % 2 == 0:
            self.view.frame(self)


# ── the window ─────────────────────────────────────────────────────────────
class Slider:
    def __init__(self, label, lo, hi, get, put, y, fmt="{:.0f}"):
        self.label, self.lo, self.hi, self.get, self.put = label, lo, hi, get, put
        self.rect, self.fmt = pygame.Rect(700, y, 250, 16), fmt

    def draw(self, scr, font):
        v = self.get()
        pygame.draw.rect(scr, (60, 64, 70), self.rect, border_radius=4)
        x = self.rect.x + int((v - self.lo) / (self.hi - self.lo) * self.rect.w)
        pygame.draw.circle(scr, HOT, (x, self.rect.centery), 8)
        scr.blit(font.render("{}  {}".format(self.label, self.fmt.format(v)),
                             True, FG), (self.rect.right + 14, self.rect.y - 2))

    def drag(self, pos):
        if self.rect.inflate(16, 20).collidepoint(pos):
            f = max(0.0, min(1.0, (pos[0] - self.rect.x) / self.rect.w))
            self.put(self.lo + f * (self.hi - self.lo))


class View:
    BOX = (0.55, 1.1, 0.3)            # half sizes: x across, y along, z through

    def __init__(self):
        pygame.mixer.pre_init(SR, -16, 1, 256)
        pygame.init()
        self.scr = pygame.display.set_mode((W, H))
        pygame.display.set_caption("pebble gym")
        self.font = pygame.font.SysFont("menlo,monaco,couriernew", 13)
        self.big = pygame.font.SysFont("menlo,monaco,couriernew", 16, bold=True)
        self.clock, self.sound = pygame.time.Clock(), Sound()
        self.hist = deque(maxlen=1500)          # 30 s of (heard, speed, on_it)
        self.buttons, self.sliders, self.fast = [], [], 1
        self.n = 0

    def build(self, gym):
        h = gym.hand
        names = (("search", lambda: h.pick_up("search")),
                 ("put down", h.put_down),
                 ("still", lambda: h.pick_up("still")),
                 ("spin", lambda: h.pick_up("spin")),
                 ("rock", lambda: h.pick_up("rock")),
                 ("shake", lambda: h.pick_up("shake")),
                 ("tumble", lambda: h.pick_up("tumble")),
                 ("sound", self._toggle_sound),
                 ("speed x1/x4", self._toggle_fast))
        for i, (name, fn) in enumerate(names):
            r = pygame.Rect(700 + (i % 3) * 136, 70 + (i // 3) * 40, 126, 30)
            self.buttons.append((r, name, fn))
        mk = lambda a: (lambda: getattr(h, a), lambda v: setattr(h, a, v))
        self.sliders = [
            Slider("hand speed dps", 30, 350, *mk("speed"), 210),
            Slider("wobble dps", 0, 40, *mk("wobble"), 244),
            Slider("follow hint", 0, 1, *mk("follow"), 278, "{:.2f}"),
            Slider("patience s", 15, 240, *mk("patience"), 312)]
        gym.world.on_note = self.sound.note

    def _toggle_sound(self):
        self.sound.on = not self.sound.on

    def _toggle_fast(self):
        self.fast = 4 if self.fast == 1 else 1

    def frame(self, gym):
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN
                                         and e.key == pygame.K_ESCAPE):
                raise Quit()
            if e.type == pygame.MOUSEBUTTONDOWN:
                for r, _, fn in self.buttons:
                    if r.collidepoint(e.pos):
                        fn()
            if e.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION) \
                    and pygame.mouse.get_pressed()[0]:
                for s in self.sliders:
                    s.drag(e.pos)
        w, h = gym.world, gym.hand
        on_it = h._listen() == "on"
        self.hist.append((h.heard if w.in_hand else None, G.norm(w.w), on_it))
        self.n += 1
        if self.n % self.fast:                  # fast: draw every 4th frame
            return
        scr = self.scr
        scr.fill(BG)
        self._box(w)
        self._timeline()
        for r, name, _ in self.buttons:
            live = name == h.mode or (name == "sound" and self.sound.on)
            pygame.draw.rect(scr, HOT if live else (60, 64, 70), r, border_radius=6)
            t = self.font.render(name, True, BG if live else FG)
            scr.blit(t, t.get_rect(center=r.center))
        for s in self.sliders:
            s.draw(scr, self.font)
        scr.blit(self.big.render("secret: " + gym.secret[:105], True, FG), (20, 12))
        scr.blit(self.font.render(gym.secret[105:230], True, FG), (20, 34))
        face, off = self._face(w.up)
        info = ("{:5.0f} s   {}   up: {} ({:.0f} deg off)   turning {:.0f} dps"
                .format(w.t, "IN HAND" if w.in_hand else "on the table", face,
                        off, G.norm(w.w)))
        scr.blit(self.font.render(info, True, FG), (700, 48))
        scr.blit(self.font.render("hand: " + h.say[:60], True, HOT), (700, 350))
        scr.blit(self.font.render(
            "heard warmth: " + ("-" if h.heard is None else "{:.2f}".format(h.heard))
            + "    best so far: {:.2f}".format(h.best_w), True, FG), (700, 372))
        for i, line in enumerate(gym.lines):
            scr.blit(self.font.render(line[:118], True, DIM), (20, 590 + i * 15))
        pygame.display.flip()
        self.clock.tick(50)

    @staticmethod
    def _face(up):
        name = max(G.FACES, key=lambda k: G.dot(G.FACES[k], up))
        return name, G.angle_deg(G.FACES[name], up)

    def _proj(self, p):
        """World (z up) to the screen, seen from the front, a little above."""
        yaw, pit = math.radians(-28), math.radians(24)
        x = p[0] * math.cos(yaw) - p[1] * math.sin(yaw)
        y = p[0] * math.sin(yaw) + p[1] * math.cos(yaw)
        z = p[2]
        depth = y * math.cos(pit) - z * math.sin(pit)   # the eye is above
        up = y * math.sin(pit) + z * math.cos(pit)
        return (340 + 150 * x, 250 - 150 * up), depth

    def _box(self, w):
        scr, R, (bx, by, bz) = self.scr, w.R, self.BOX
        pygame.draw.ellipse(scr, (38, 41, 46), (90, 330, 500, 110))   # the table
        lift = 0.0 if w.in_hand else -0.9
        def world(v):
            return (R[0][0] * v[0] + R[0][1] * v[1] + R[0][2] * v[2],
                    R[1][0] * v[0] + R[1][1] * v[1] + R[1][2] * v[2],
                    R[2][0] * v[0] + R[2][1] * v[1] + R[2][2] * v[2] + lift)
        faces = (("Z+", (0, 0, 1), (60, 130, 200)), ("Z-", (0, 0, -1), (70, 74, 80)),
                 ("X+", (1, 0, 0), (170, 90, 80)), ("X-", (-1, 0, 0), (110, 70, 66)),
                 ("Y+", (0, 1, 0), (90, 160, 100)), ("Y-", (0, -1, 0), (66, 110, 74)))
        draw = []
        for name, n, col in faces:
            a = [i for i in range(3) if n[i] == 0]
            quad = []
            for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                v = [n[0] * bx, n[1] * by, n[2] * bz]
                v[a[0]] = sa * (bx, by, bz)[a[0]]
                v[a[1]] = sb * (bx, by, bz)[a[1]]
                quad.append(self._proj(world(v)))
            centre, depth = self._proj(world((n[0] * bx, n[1] * by, n[2] * bz)))
            draw.append((depth, name, col, [q[0] for q in quad], centre))
        for depth, name, col, pts, centre in sorted(draw, reverse=True):
            pygame.draw.polygon(scr, col, pts)
            pygame.draw.polygon(scr, BG, pts, 2)
        for depth, name, col, pts, centre in sorted(draw)[:3]:   # the near ones
            t = self.font.render(name, True, FG)
            scr.blit(t, t.get_rect(center=centre))
        scr.blit(self.font.render("blue = screen (Z+)   green = top end (Y+)   "
                                  "red = right side (X+)", True, DIM), (20, 62))

    def _timeline(self):
        scr = self.scr
        r = pygame.Rect(20, 450, 660, 125)
        pygame.draw.rect(scr, (32, 35, 40), r)
        scr.blit(self.font.render("last 30 s    orange: warmth heard (0..1)    "
                                  "blue: turning speed (0..300 dps)    "
                                  "white bar: on it", True, DIM), (20, 432))
        n = len(self.hist)
        pw, ps = [], []
        for i, (hw, sp, on) in enumerate(self.hist):
            x = r.right - (n - i) * r.w / 1500.0
            if on:
                pygame.draw.line(scr, FG, (x, r.y + 2), (x, r.y + 8))
            ps.append((x, r.bottom - min(1.0, sp / 300.0) * (r.h - 4) - 2))
            if hw is None:
                if len(pw) > 1:
                    pygame.draw.lines(scr, HOT, False, pw, 2)
                pw = []
            else:
                pw.append((x, r.bottom - hw * (r.h - 4) - 2))
        if len(ps) > 1:
            pygame.draw.lines(scr, COOL, False, ps, 1)
        if len(pw) > 1:
            pygame.draw.lines(scr, HOT, False, pw, 2)


async def main_async(args):
    src = os.path.realpath(args.creature)
    path = args.instinct or os.path.join(src, "seed_instinct.py")
    with open(path) as f:
        code = f.read()
    view = View()
    gym = ViewGym(src, view)
    view.build(gym)
    env = gym.env()
    exec(code, env)
    if args.frames:                             # a self-test without a person
        gym.hand.pick_up("search")
        view.clock = SimpleNamespace(tick=lambda *_: None)   # as fast as it goes
        n0 = view.n
        orig = view.frame

        def counted(g):
            orig(g)
            if view.n - n0 >= args.frames:
                raise Quit()
        view.frame = counted
    try:
        await env["run"]()
    except Quit:
        pass
    if args.shot:
        pygame.image.save(view.scr, args.shot)
    print("t={:.0f}s  last secret: {}  | finds: {}".format(
        gym.world.t, gym.secret[:50], gym.finds))
    pygame.quit()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("creature")
    ap.add_argument("--instinct", default=None)
    ap.add_argument("--shot", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--frames", type=int, default=0, help=argparse.SUPPRESS)
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
