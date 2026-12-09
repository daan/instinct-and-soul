"""Live IMU view for the M5Stack CoreS3 (UIFlow2 MicroPython).

Standalone experiment: put the CoreS3 on the desktop and watch whether
typing, mouse use or leaning on the desk shows up in the accelerometer.

The BMI270 is read directly over I2C so it can run at a high data rate
and the +-2 g range (the M5 driver leaves it at 100 Hz / +-8 g, which
filters out the sharp key-tap transients). Samples are processed in
10 ms blocks; the screen shows per-block envelopes and peaks.

Screen:
    top bar      peak and RMS vibration of the last block (milli-g), the
                 quiet-floor estimate and peak/floor ratio, sample rate
    scope        per-block min..max envelope of the high-passed
                 accelerometer (x red, y green, z blue), gyro peak grey;
                 ~3.2 s across the screen
    activity     largest peak of the last ~0.3 s vs. threshold
    history      one bar per 0.5 s (largest peak) for the last ~64 s

Touch:  left third = scope gain down, right third = gain up,
        middle = toggle CSV logging over serial per block
        (t_ms, peak_mg, rms_mg, gyro_peak_dps, ax_min, ax_max, ay_min, ay_max, az_min, az_max).

Run:    mpremote connect /dev/ttyACM0 resume run tools/imu_viz.py
"""

import math
import struct
import time

import M5
from M5 import Lcd, Widgets
from machine import I2C, Pin

# ---- BMI270 --------------------------------------------------------------
BMI_ADDR = 0x69
REG_DATA = 0x0C          # acc x,y,z then gyr x,y,z, int16 little endian
REG_ACC_CONF = 0x40
REG_ACC_RANGE = 0x41
REG_GYR_CONF = 0x42
ACC_ODR = 0x0B           # 0x08=100 0x09=200 0x0A=400 0x0B=800 0x0C=1600 Hz
ACC_CONF = 0xA0 | ACC_ODR   # filter_perf=1, bwp=normal
ACC_RANGE = 0x00         # 0=+-2g 1=+-4g 2=+-8g 3=+-16g
GYR_CONF = 0xAB          # 800 Hz, normal bandwidth (gyro stays +-2000 dps)
ACC_LSB_PER_G = 16384.0
GYR_LSB_PER_DPS = 16.384

# FT6336 touch controller, read directly: M5.update() through the M5 driver
# breaks our machine.I2C bus access, so the M5 touch API is not used here.
TOUCH_ADDR = 0x38
REG_TOUCH = 0x02         # TD_STATUS, P1_XH, P1_XL, P1_YH, P1_YL

# ---- processing ------------------------------------------------------------
BLOCK_MS = 10
HP_SHIFT = 8             # gravity tracker time constant = 2**8 samples (~0.3 s at 800 Hz)
ACT_WIN = 30             # blocks (~0.3 s) for the activity readout
FLOOR_WIN = 400          # blocks (~4 s) over which the quiet floor is the minimum block RMS
THRESH_MG = 10.0         # activity threshold on the peak, milli-g; tune while watching
FULL_MG = 60.0           # bars reach full height here
GAINS = (200, 400, 800, 1600, 3200, 6400)   # scope px per g
GYRO_GAIN = 2.0          # scope px per deg/s
LOG_SERIAL = False

# ---- screen ------------------------------------------------------------------
W, H = 320, 240
TOP_H = 28
SCOPE_Y0, SCOPE_Y1 = 30, 150
BAR_Y, BAR_H = 158, 22
HIST_Y0, HIST_Y1 = 190, 238
HIST_BAR_W = 5
HIST_N = W // HIST_BAR_W
BG, GRID, TXT, DIM = 0x000000, 0x202830, 0xFFFFFF, 0x8A97A8
RED, GREEN, BLUE, GREY, AMBER, OK = 0xFF5050, 0x50E070, 0x60A0FF, 0xA0A0A0, 0xE0A030, 0x3CC46A


def text(s, x, y, font, color, bg=BG, right=False):
    Lcd.setFont(font)
    Lcd.setTextColor(color, bg)
    if right:
        Lcd.drawRightString(s, x, y)
    else:
        Lcd.drawString(s, x, y)


def draw_static():
    Lcd.fillScreen(BG)
    mid = (SCOPE_Y0 + SCOPE_Y1) // 2
    Lcd.drawLine(0, mid, W, mid, GRID)
    Lcd.drawLine(0, SCOPE_Y1 + 1, W, SCOPE_Y1 + 1, GRID)
    text("x", 2, SCOPE_Y0 + 2, Widgets.FONTS.DejaVu9, RED)
    text("y", 12, SCOPE_Y0 + 2, Widgets.FONTS.DejaVu9, GREEN)
    text("z", 22, SCOPE_Y0 + 2, Widgets.FONTS.DejaVu9, BLUE)
    text("gyro", 32, SCOPE_Y0 + 2, Widgets.FONTS.DejaVu9, GREY)
    text("activity (peak, 0.3 s)", 2, BAR_Y - 12, Widgets.FONTS.DejaVu9, DIM)
    text("history 0.5 s/bar (peak)", 2, HIST_Y0 - 12, Widgets.FONTS.DejaVu9, DIM)


def draw_bar(peak_mg):
    x0, w = 70, W - 80
    Lcd.fillRect(x0, BAR_Y, w, BAR_H, GRID)
    fill = int(min(1.0, peak_mg / FULL_MG) * w)
    active = peak_mg >= THRESH_MG
    Lcd.fillRect(x0, BAR_Y, fill, BAR_H, AMBER if active else OK)
    xt = x0 + int(min(1.0, THRESH_MG / FULL_MG) * w)
    Lcd.drawLine(xt, BAR_Y - 2, xt, BAR_Y + BAR_H + 2, TXT)
    text("%5.1f mg" % peak_mg, 2, BAR_Y + 4, Widgets.FONTS.DejaVu12, TXT)
    text("ACTIVE" if active else "quiet", W - 2, BAR_Y + 4,
         Widgets.FONTS.DejaVu12, AMBER if active else DIM, right=True)


def draw_hist(hist):
    Lcd.fillRect(0, HIST_Y0, W, HIST_Y1 - HIST_Y0, BG)
    hh = HIST_Y1 - HIST_Y0
    yt = HIST_Y1 - int(min(1.0, THRESH_MG / FULL_MG) * hh)
    Lcd.drawLine(0, yt, W, yt, GRID)
    x = W - len(hist) * HIST_BAR_W
    for v in hist:
        h = max(1, int(min(1.0, v / FULL_MG) * hh))
        Lcd.fillRect(x, HIST_Y1 - h, HIST_BAR_W - 1, h, AMBER if v >= THRESH_MG else OK)
        x += HIST_BAR_W


def setup_imu():
    i2c = I2C(0, scl=Pin(11), sda=Pin(12), freq=400000)
    if i2c.readfrom_mem(BMI_ADDR, 0x00, 1)[0] != 0x24:
        raise OSError("BMI270 not found")
    i2c.writeto_mem(BMI_ADDR, REG_ACC_CONF, bytes([ACC_CONF]))
    i2c.writeto_mem(BMI_ADDR, REG_ACC_RANGE, bytes([ACC_RANGE]))
    i2c.writeto_mem(BMI_ADDR, REG_GYR_CONF, bytes([GYR_CONF]))
    time.sleep_ms(50)        # let the sensor settle after reconfiguration
    print("BMI270 acc_conf=%02x range=%02x gyr_conf=%02x" % (
        i2c.readfrom_mem(BMI_ADDR, REG_ACC_CONF, 1)[0],
        i2c.readfrom_mem(BMI_ADDR, REG_ACC_RANGE, 1)[0],
        i2c.readfrom_mem(BMI_ADDR, REG_GYR_CONF, 1)[0]))
    return i2c


def read_touch(i2c, tbuf):
    """Return (x, y) of the first touch point, or None."""
    try:
        i2c.readfrom_mem_into(TOUCH_ADDR, REG_TOUCH, tbuf)
    except OSError:
        return None
    if tbuf[0] & 0x0F == 0:
        return None
    return ((tbuf[1] & 0x0F) << 8) | tbuf[2], ((tbuf[3] & 0x0F) << 8) | tbuf[4]


def main():
    M5.begin()
    draw_static()
    i2c = setup_imu()
    buf = bytearray(12)
    tbuf = bytearray(5)
    last = bytes(12)
    gain_i = 2
    logging = LOG_SERIAL
    mid = (SCOPE_Y0 + SCOPE_Y1) // 2

    # gravity trackers, fixed point scaled by 2**HP_SHIFT; seeded from first sample
    i2c.readfrom_mem_into(BMI_ADDR, REG_DATA, buf)
    ax, ay, az, gx, gy, gz = struct.unpack("<hhhhhh", buf)
    ex, ey, ez = ax << HP_SHIFT, ay << HP_SHIFT, az << HP_SHIFT
    gm0 = int(math.sqrt(gx * gx + gy * gy + gz * gz))
    eg = gm0 << HP_SHIFT

    # per-block accumulators
    big = 1 << 30
    mnx = mny = mnz = big
    mxx = mxy = mxz = -big
    pk2 = 0            # max |ac|^2 in block
    ss = 0             # sum |ac|^2
    gpk = 0
    n_blk = 0
    n_samp = 0
    rate = 0
    act = [0.0] * ACT_WIN
    ai = 0
    floors = []
    hist = []
    hist_pk = 0.0
    x = 0
    t0 = time.ticks_ms()
    t_blk = t_ui = t_rate = t_hist = t0
    touch_down = False
    peak_mg = rms_mg = floor_mg = 0.0

    k = GAINS[gain_i] / ACC_LSB_PER_G
    n_err = 0
    while True:
        try:
            i2c.readfrom_mem_into(BMI_ADDR, REG_DATA, buf)
        except OSError:          # occasional NACK when the M5 driver uses the bus
            n_err += 1
            if n_err % 500 == 0:
                print("i2c read errors:", n_err)
            time.sleep_ms(1)
            continue
        if buf == last:
            continue
        last = bytes(buf)
        ax, ay, az, gx, gy, gz = struct.unpack("<hhhhhh", buf)
        n_samp += 1
        # high-pass: ac = a - ema; ema tracked in fixed point
        ex += ax - (ex >> HP_SHIFT); cx = ax - (ex >> HP_SHIFT)
        ey += ay - (ey >> HP_SHIFT); cy = ay - (ey >> HP_SHIFT)
        ez += az - (ez >> HP_SHIFT); cz = az - (ez >> HP_SHIFT)
        m2 = cx * cx + cy * cy + cz * cz
        ss += m2
        if m2 > pk2:
            pk2 = m2
        if cx < mnx: mnx = cx
        if cx > mxx: mxx = cx
        if cy < mny: mny = cy
        if cy > mxy: mxy = cy
        if cz < mnz: mnz = cz
        if cz > mxz: mxz = cz
        gm = int(math.sqrt(gx * gx + gy * gy + gz * gz))
        eg += gm - (eg >> HP_SHIFT)
        gc = abs(gm - (eg >> HP_SHIFT))
        if gc > gpk:
            gpk = gc
        n_blk += 1

        now = time.ticks_ms()
        if time.ticks_diff(now, t_blk) < BLOCK_MS:
            continue
        t_blk = now

        # ---- block done: statistics ----
        peak_mg = math.sqrt(pk2) / ACC_LSB_PER_G * 1000
        rms_mg = math.sqrt(ss / n_blk) / ACC_LSB_PER_G * 1000
        gyro_pk = gpk / GYR_LSB_PER_DPS
        act[ai] = peak_mg
        ai = (ai + 1) % ACT_WIN
        floors.append(rms_mg)
        if len(floors) > FLOOR_WIN:
            floors.pop(0)
        if peak_mg > hist_pk:
            hist_pk = peak_mg
        if logging:
            print("%d,%.2f,%.2f,%.2f,%d,%d,%d,%d,%d,%d" % (
                time.ticks_diff(now, t0), peak_mg, rms_mg, gyro_pk, mnx, mxx, mny, mxy, mnz, mxz))

        # ---- scope column ----
        Lcd.drawLine(x, SCOPE_Y0, x, SCOPE_Y1, BG)
        Lcd.drawPixel(x, mid, GRID)
        yg = mid - int(gyro_pk * GYRO_GAIN)
        Lcd.drawLine(x, mid, x, max(SCOPE_Y0, yg), GREY)
        for lo, hi, col in ((mnx, mxx, RED), (mny, mxy, GREEN), (mnz, mxz, BLUE)):
            y1 = min(SCOPE_Y1, max(SCOPE_Y0, mid - int(hi * k)))
            y2 = min(SCOPE_Y1, max(SCOPE_Y0, mid - int(lo * k)))
            Lcd.drawLine(x, y1, x, y2, col)
        x = (x + 1) % W
        Lcd.drawLine(x, SCOPE_Y0, x, SCOPE_Y1, GRID)

        mnx = mny = mnz = big
        mxx = mxy = mxz = -big
        pk2 = ss = gpk = n_blk = 0

        # ---- slow UI ----
        if time.ticks_diff(now, t_ui) >= 100:
            t_ui = now
            touch = read_touch(i2c, tbuf)
            down = touch is not None
            if down and not touch_down:
                tx = touch[0]
                print("# touch", touch)
                if tx < W // 3:
                    gain_i = max(0, gain_i - 1)
                elif tx > 2 * W // 3:
                    gain_i = min(len(GAINS) - 1, gain_i + 1)
                else:
                    logging = not logging
                    print("# logging", "on" if logging else "off")
                k = GAINS[gain_i] / ACC_LSB_PER_G
            touch_down = down
            floor_mg = min(floors) if floors else 0.0
            act_pk = max(act)
            Lcd.fillRect(0, 0, W, TOP_H, BG)
            text("peak %5.1f  rms %4.1f mg" % (peak_mg, rms_mg), 2, 2, Widgets.FONTS.DejaVu12, TXT)
            text("%d Hz  gain %d%s" % (rate, GAINS[gain_i], "  LOG" if logging else ""), W - 2, 2,
                 Widgets.FONTS.DejaVu12, DIM, right=True)
            ratio = act_pk / floor_mg if floor_mg > 0 else 0.0
            text("floor %.1f mg   activity/floor x%.1f" % (floor_mg, ratio), 2, 15,
                 Widgets.FONTS.DejaVu9, DIM)
            draw_bar(act_pk)
        if time.ticks_diff(now, t_hist) >= 500:
            t_hist = now
            hist.append(hist_pk)
            hist_pk = 0.0
            if len(hist) > HIST_N:
                hist.pop(0)
            draw_hist(hist)
        if time.ticks_diff(now, t_rate) >= 1000:
            rate = n_samp
            n_samp = 0
            t_rate = now
            if not logging:
                print("rate %d Hz  i2c_err %d  peak %.1f  rms %.1f  floor %.1f mg  gyro %.1f dps" % (
                    rate, n_err, max(act), rms_mg, floor_mg, gyro_pk))
            n_err = 0


main()
