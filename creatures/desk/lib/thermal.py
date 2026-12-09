"""
thermal.py — the M5 Thermal2 unit (MLX90640 behind its own MCU) at 0x32.

The unit does the heavy part on board and serves a 32x24 image of raw
temperatures, half the pixels per subpage. This driver assembles the image
and reduces it to ONE percept: the largest warm shape above the room.

    t = Thermal(i2c)            # arms the unit; t.ok says whether it answered
    if t.poll():                # non-blocking: True when a new subpage came in
        w = t.warm()            # see below

    warm() -> {"present": bool, "area": px, "cx": 0..31, "cy": 0..23,
               "excess_c": mean C above the room, "ambient_c": the room,
               "box": (x0, y0, x1, y1), "age_ms": how stale}

A warm SHAPE in the camera's frame: never "a person". A mug, a laptop and
sunlight are warm shapes too. The room is the unit's own frame median, the
threshold is the room + delta_c (set_delta), and the shape is the largest
4-connected region above it, its centre weighted by warmth.

Ported from the robot dog's perception pump (tag menagerie-2026-09, where
it was tuned on a tabletop); register notes are in that tag's
test/STICKS3/test_thermal. Runs at ~4 full images a second.
"""
import struct
import time

ADDR = 0x32
W, H = 32, 24
MIN_AREA = 2                # px; a single hot pixel is noise


def celsius(raw):
    return raw / 128 - 64


def largest_blob(frame, thr_raw, amb_raw, min_area=MIN_AREA):
    """Largest 4-connected component of pixels > thr_raw in a row-major
    32x24 frame. Returns (area, cx, cy, mean_excess_c, x0, y0, x1, y1) or
    None. Centre and excess are measured over the ROOM, not the threshold."""
    visited = bytearray(768)
    best = None
    for start in range(768):
        if visited[start] or frame[start] <= thr_raw:
            continue
        stack = [start]
        visited[start] = 1
        area = wsum = wx = wy = 0
        x0, y0, x1, y1 = 31, 23, 0, 0
        while stack:
            i = stack.pop()
            x = i & 31
            y = i >> 5
            w = frame[i] - amb_raw
            area += 1
            wsum += w
            wx += w * x
            wy += w * y
            if x < x0: x0 = x
            if x > x1: x1 = x
            if y < y0: y0 = y
            if y > y1: y1 = y
            if x > 0 and not visited[i - 1] and frame[i - 1] > thr_raw:
                visited[i - 1] = 1
                stack.append(i - 1)
            if x < 31 and not visited[i + 1] and frame[i + 1] > thr_raw:
                visited[i + 1] = 1
                stack.append(i + 1)
            if y > 0 and not visited[i - 32] and frame[i - 32] > thr_raw:
                visited[i - 32] = 1
                stack.append(i - 32)
            if y < 23 and not visited[i + 32] and frame[i + 32] > thr_raw:
                visited[i + 32] = 1
                stack.append(i + 32)
        if area >= min_area and wsum > 0 and (best is None or area > best[0]):
            best = (area, wx / wsum, wy / wsum, (wsum / area) / 128,
                    x0, y0, x1, y1)
    return best


class Thermal:
    def __init__(self, i2c, delta_c=2.5):
        self.i2c = i2c
        self.delta_c = delta_c
        self.frame = [0] * 768
        self._have = [False, False]
        self._warm = {"present": False, "area": 0, "cx": 0.0, "cy": 0.0,
                      "excess_c": 0.0, "ambient_c": 0.0, "box": None}
        self._t = time.ticks_ms()
        self.frames = 0
        self.ok = False
        try:
            i2c.writeto_mem(ADDR, 0x0B, b"\x04")    # 8 Hz subpages: ~4 images/s
            i2c.writeto_mem(ADDR, 0x6E, b"\x00")    # arm data-ready
            self.ok = True
        except OSError:
            pass

    def set_delta(self, c):
        self.delta_c = float(c)

    def poll(self):
        """Read a subpage if one is ready. True when the percept was renewed
        (that needs both subpages once, then every subpage refreshes it)."""
        if not self.ok:
            return False
        i2c = self.i2c
        ctrl = i2c.readfrom_mem(ADDR, 0x6E, 2)
        if not (ctrl[0] & 0x01):
            return False
        subpage = ctrl[1] & 1
        ov = struct.unpack("<HHHBBHBBHBB", i2c.readfrom_mem(ADDR, 0x70, 16))
        med = ov[0]                                  # the unit's own median
        buf = i2c.readfrom_mem(ADDR, 0x80, 768)
        i2c.writeto_mem(ADDR, 0x6E, b"\x00")
        vals = struct.unpack("<384H", buf)
        frame = self.frame
        for i in range(384):                         # chessboard interlace
            y = i >> 4
            frame[(y << 5) + ((i & 15) << 1) + ((y & 1) != subpage)] = vals[i]
        self._have[subpage] = True
        if not (self._have[0] and self._have[1]):
            return False
        b = largest_blob(frame, med + int(self.delta_c * 128), med)
        w = self._warm
        w["ambient_c"] = celsius(med)
        if b is None:
            w["present"], w["area"], w["excess_c"], w["box"] = False, 0, 0.0, None
        else:
            w["present"], w["area"], w["cx"], w["cy"] = True, b[0], b[1], b[2]
            w["excess_c"], w["box"] = b[3], b[4:8]
        self._t = time.ticks_ms()
        self.frames += 1
        return True

    def warm(self):
        d = dict(self._warm)
        d["age_ms"] = time.ticks_diff(time.ticks_ms(), self._t)
        return d
