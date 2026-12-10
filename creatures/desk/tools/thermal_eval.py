"""
thermal_eval.py — how well does the Thermal2 tell presence, judged by the
webcam? HOST side (CPython + numpy), reads one day of ground_truth.py logs.

    python tools/thermal_eval.py                       # today
    python tools/thermal_eval.py logs/gt/20261209      # a given day
    python tools/thermal_eval.py --warm 25 --hold 3    # the rule to time

The truth is labels.csv: "desk" = present, "none" = absent. "near" is left
out of the scores (in the office of 2026-12-09 it is mostly people passing
the doorway behind the desk) and reported on its own. Every thermal frame
(thermal.csv, one a second) is matched to the nearest label within 1.5 s
and to the ultrasonic (sense.csv) within 1 s.

What it prints:

  rules      per-frame candidate rules a CoreS3 could run, each with its
             AUC (1.0 = perfect separation), the threshold with the best
             balanced accuracy, and the hit / false-alarm rates there —
             raw, and after a causal 5-frame median (what a device can do):
               warm>N        pixels more than N C above the frame median
               max-median    the hottest pixel above the median; both come
                             from the unit's 16-byte overview registers,
                             so this one needs no full-frame read at all
               masked ...    the same, minus pixels warm in the EMPTY room
                             (a screen, a laptop: learned from this day)
               bg-sub ...    per-pixel background = mean empty frame
               blob area     the largest 4-connected warm region
               range         the ultrasonic, nearer = more present
             The masked and bg-sub rules learn from the day they score, so
             they read optimistic.
  posture    the chosen rule (--warm, pixels >2.5 C) split by desk height
             (--sit-mm and below = sitting), with the ultrasonic beside it
  absences   each camera-"none" stretch of at least --min-away s: when the
             rule (held --hold frames) and the range (<1 m) flip relative
             to the camera at leaving and arriving, and how many frames of
             the absence each falsely called present
  misses     the rule's errors more than 5 s from any camera change, which
             are the ones worth looking up in clips/

Frames are row-major 32x24 as the unit sees them; degC = raw / 128 - 64.
"""

import argparse
import csv
import datetime as dt
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LOGS = os.path.abspath(os.path.join(HERE, "..", "logs", "gt"))


def hhmmss(t):
    return dt.datetime.fromtimestamp(t).strftime("%H:%M:%S")


def nearest(ts, t):
    i = np.clip(np.searchsorted(ts, t), 1, len(ts) - 1)
    j = np.where(np.abs(ts[i - 1] - t) < np.abs(ts[i] - t), i - 1, i)
    return j, np.abs(ts[j] - t)


def auc(score, pos, neg):
    s = np.concatenate([score[pos], score[neg]])
    y = np.concatenate([np.ones(pos.sum()), np.zeros(neg.sum())])
    _, inv, cnt = np.unique(s, return_inverse=True, return_counts=True)
    first = np.concatenate([[0], np.cumsum(cnt)[:-1]])
    r = (first + (cnt + 1) / 2.0)[inv]            # average ranks, ties shared
    npos, nneg = y.sum(), len(y) - y.sum()
    return (r[y == 1].sum() - npos * (npos + 1) / 2) / (npos * nneg)


def best(score, pos, neg):
    """(balanced accuracy, threshold, hit rate, false-alarm rate)"""
    cand = np.unique(np.percentile(np.concatenate([score[pos], score[neg]]),
                                   np.linspace(0, 100, 401)))
    out = None
    for c in cand:
        tpr = (score[pos] >= c).mean()
        fpr = (score[neg] >= c).mean()
        ba = (tpr + 1 - fpr) / 2
        if out is None or ba > out[0]:
            out = (ba, c, tpr, fpr)
    return out


def causal_median(x, n):
    if n <= 1:
        return x.astype(float)
    return np.array([np.median(x[max(0, i - n + 1):i + 1]) for i in range(len(x))])


def held(p, n):
    """A held decision: flips only after n frames in a row agree."""
    out = np.empty_like(p)
    cur, run, last = p[0], 0, p[0]
    for i, v in enumerate(p):
        run = run + 1 if v == last else 1
        last = v
        if v != cur and run >= n:
            cur = v
        out[i] = cur
    return out


def largest_blob(m):
    seen = np.zeros_like(m)
    best_a = 0
    H, W = m.shape
    for y0 in range(H):
        for x0 in range(W):
            if m[y0, x0] and not seen[y0, x0]:
                stack = [(y0, x0)]
                seen[y0, x0] = True
                a = 0
                while stack:
                    y, x = stack.pop()
                    a += 1
                    for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                        if 0 <= yy < H and 0 <= xx < W and m[yy, xx] and not seen[yy, xx]:
                            seen[yy, xx] = True
                            stack.append((yy, xx))
                best_a = max(best_a, a)
    return best_a


def load(day):
    lab = list(csv.DictReader(open(os.path.join(day, "labels.csv"))))
    th = list(csv.DictReader(open(os.path.join(day, "thermal.csv"))))
    # a header change moves the older rows aside as sense.csv.N.old
    import glob
    sen = []
    for path in sorted(glob.glob(os.path.join(day, "sense.csv.*.old"))) + [os.path.join(day, "sense.csv")]:
        if os.path.exists(path):
            sen += list(csv.DictReader(open(path)))
    sen.sort(key=lambda r: float(r["host_t"]))
    if not th:
        sys.exit("no thermal rows in " + day)
    lt = np.array([float(r["host_t"]) for r in lab])
    state = np.array([r["state"] for r in lab])
    T = np.array([float(r["host_t"]) for r in th])
    F = np.stack([np.frombuffer(bytes.fromhex(r["frame_hex"]), "<u2").reshape(24, 32) / 128.0 - 64
                  for r in th])
    MED = np.array([float(r["med_c"]) for r in th])
    j, dj = nearest(lt, T)
    truth = np.where(dj < 1.5, state[j], "?")
    rs = [r for r in sen if r["mm"] not in ("", None)]
    st = np.array([float(r["host_t"]) for r in rs])
    k, dk = nearest(st, T)
    mm = np.where(dk < 1.0, np.array([int(r["mm"]) for r in rs])[k], -1)
    hs = [r for r in sen if r.get("height_mm")]
    ht = np.array([float(r["host_t"]) for r in hs])
    k, dk = nearest(ht, T)
    height = np.where(dk < 5.0, np.array([int(r["height_mm"]) for r in hs])[k], -1)
    return T, F, MED, truth, mm, height


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("day", nargs="?", default=os.path.join(LOGS, dt.date.today().strftime("%Y%m%d")),
                    help="a day directory under logs/gt (default: today)")
    ap.add_argument("--warm", type=int, default=25, help="the rule: at least this many pixels >2.5 C above the median")
    ap.add_argument("--hold", type=int, default=3, help="frames in a row before the rule flips")
    ap.add_argument("--sit-mm", type=int, default=900, help="desk height at or below this = sitting")
    ap.add_argument("--min-away", type=float, default=60, help="shortest camera absence to time, s")
    ap.add_argument("--no-blob", action="store_true", help="skip the (slow) blob-area rule")
    a = ap.parse_args()

    T, F, MED, truth, mm, height = load(a.day)
    present, absent = truth == "desk", truth == "none"
    print("%s: %d frames %s-%s | desk %d  none %d  near %d  unmatched %d" % (
        a.day, len(T), hhmmss(T[0]), hhmmss(T[-1]), present.sum(), absent.sum(),
        (truth == "near").sum(), (truth == "?").sum()))
    if not present.any() or not absent.any():
        sys.exit("need both present and absent frames to score")

    d = F - MED[:, None, None]
    bg = F[absent].mean(0)
    mask = (bg - np.median(bg)) < 1.5
    rules = {
        "warm>1.5": (d > 1.5).sum((1, 2)),
        "warm>2.5": (d > 2.5).sum((1, 2)),
        "warm>4.0": (d > 4.0).sum((1, 2)),
        "max-median C": d.reshape(len(T), -1).max(1),
        "masked warm>2.5": ((d > 2.5) & mask).sum((1, 2)),
        "masked max-median": np.where(mask, d, -99.0).reshape(len(T), -1).max(1),
        "bg-sub >2.0": ((F - bg) > 2.0).sum((1, 2)),
        "range (-mm)": np.where(mm > 0, -mm, -9999),
    }
    if not a.no_blob:
        rules["blob>2.5 area"] = np.array([largest_blob(x > 2.5) for x in d])

    print("\nRULES (masked/bg-sub learned from this day: %d pixels warm in the empty room)" % (~mask).sum())
    print("%-19s %6s %9s %6s %6s | 5-frame median: %6s %6s %6s" % ("rule", "AUC", "thr", "hit", "false", "AUC", "hit", "false"))
    for name, f in rules.items():
        f = f.astype(float)
        b = best(f, present, absent)
        fs = causal_median(f, 5)
        b5 = best(fs, present, absent)
        print("%-19s %6.3f %9.2f %6.3f %6.3f |                 %6.3f %6.3f %6.3f" % (
            name, auc(f, present, absent), b[1], b[2], b[3], auc(fs, present, absent), b5[2], b5[3]))

    w = rules["warm>2.5"]
    pred = w >= a.warm
    rule = held(pred, a.hold)
    rng = (mm > 0) & (mm < 1000)
    print("\nPOSTURE (rule: warm>2.5 >= %d, held %d frames; range: within 1 m)" % (a.warm, a.hold))
    for name, m in (("standing", height > a.sit_mm), ("sitting", (height >= 0) & (height <= a.sit_mm))):
        p, n = m & present, m & absent
        if not p.any():
            continue
        print("  %-8s present %5d: hit %.1f%% (held %.1f%%), warm p5/med %s, range hit %.1f%% | empty %5d: false %s" % (
            name, p.sum(), 100 * pred[p].mean(), 100 * rule[p].mean(),
            np.percentile(w[p], [5, 50]).astype(int).tolist(), 100 * rng[p].mean(), n.sum(),
            "%.1f%% (held %.1f%%), warm max %d" % (100 * pred[n].mean(), 100 * rule[n].mean(), w[n].max())
            if n.any() else "-"))

    # camera segments, small gaps merged
    cam = np.where(present, 1, np.where(absent, 0, -1))
    segs = []
    for i in np.where(cam >= 0)[0]:
        if segs and segs[-1][0] == cam[i] and T[i] - segs[-1][2] < 10:
            segs[-1][2] = T[i]
        else:
            segs.append([cam[i], T[i], T[i]])

    def flip(p, t0, val, lo=-30, hi=60):
        for k in np.where((T >= t0 + lo) & (T <= t0 + hi))[0]:
            if (p[k:k + 3] == val).all():
                return "%+.0f s" % (T[k] - t0)
        return "-"

    print("\nABSENCES >= %.0f s (flip times relative to the camera; + = after it)" % a.min_away)
    for c, t0, t1 in segs:
        if c != 0 or t1 - t0 < a.min_away:
            continue
        inside = (T > t0 + 5) & (T < t1 - 5)
        print("  %s-%s (%4.0f min): leave rule %6s range %6s | arrive rule %6s range %6s | false: rule %d, range %d of %d, warm max %d" % (
            hhmmss(t0), hhmmss(t1), (t1 - t0) / 60, flip(rule, t0, False), flip(rng, t0, False),
            flip(rule, t1, True), flip(rng, t1, True), rule[inside].sum(), rng[inside].sum(),
            inside.sum(), w[inside].max() if inside.any() else 0))

    near = truth == "near"
    if near.any():
        print("\nNEAR (passers-by): %d frames, rule says present in %.0f%%" % (near.sum(), 100 * pred[near].mean()))

    changes = np.array([s[1] for s in segs[1:]])
    miss = [i for i in np.where(cam >= 0)[0]
            if pred[i] != bool(cam[i]) and (not len(changes) or np.min(np.abs(changes - T[i])) > 5)]
    print("\nMISSES away from camera changes: %d (first 20)" % len(miss))
    for i in miss[:20]:
        print("  %s camera %-4s warm %3d range %s height %s" % (hhmmss(T[i]), truth[i], w[i], mm[i], height[i]))


if __name__ == "__main__":
    main()
