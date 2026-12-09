"""
Feel the repertoire on the wrist. Nothing is written to the device:

  cd creatures/wrist/_shared
  mpremote mount . run haptic_audition.py                      # everything
  mpremote mount . exec "import haptic_audition as h; h.one('breath 6')"
  mpremote mount . exec "import haptic_audition as h; h.lib(1, 2, 3)"   # raw ids
"""
import sys
import time

sys.path.insert(0, "lib")
from machine import I2C, Pin  # noqa: E402
from haptic import Haptic, wait  # noqa: E402,F401
import repertoire as R  # noqa: E402

PAUSE_MS = 1500

_hap = None


def hap():
    global _hap
    if _hap is None:
        _hap = Haptic(I2C(0, sda=Pin(1), scl=Pin(2), freq=400000))
        ok = _hap.begin()
        print("haptic:", "calibrated" if ok else "CALIBRATION FAILED / not found")
    return _hap


def _wait_lib(h):
    time.sleep_ms(30)
    hz = None
    while h.busy():
        hz = h.resonance() or hz
        time.sleep_ms(10)
    return hz


def one(name):
    h = hap()
    if name in R.LIB:
        steps, feel = R.LIB[name]
        print("LIB  %-14s %s" % (name, feel))
        h.play(*steps)
        _wait_lib(h)
    elif name in R.ENV:
        pts, feel = R.ENV[name]
        print("ENV  %-14s %s  (%.1f s)" % (name, feel, pts[-1][0] / 1000))
        h.env_blocking(pts)
    else:
        print("unknown:", name, "— try one of", sorted(R.LIB) + sorted(R.ENV))


def lib(*ids):
    """Any ROM effect ids from TI's table (1..123), played in sequence."""
    h = hap()
    for i in ids:
        print("effect", i)
        h.play(i)
        _wait_lib(h)
        time.sleep_ms(PAUSE_MS)


def all_():
    h = hap()
    for name, _ in R.LIB_ORDER:
        one(name)
        time.sleep_ms(PAUSE_MS)
    for name, _ in R.ENV_ORDER:
        one(name)
        time.sleep_ms(PAUSE_MS)
    h.sleep()
    print("done; resonance last seen at", h.hz and "%.0f Hz" % h.hz)


if __name__ == "__main__":
    all_()
