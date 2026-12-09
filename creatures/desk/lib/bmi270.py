"""
bmi270.py — the CoreS3's BMI270, taken over as a VIBRATION sensor.

The M5 driver sets the IMU up for orientation: 100 Hz, ±8 g. Typing on a
desk surface arrives as ~10 mg key-tap transients, a few milliseconds
long — invisible at that rate and range. ../idasen-test's imu_viz
(2026-09-16) drove the chip directly at 800 Hz / ±2 g and saw typing
clearly over a sub-milligram quiet floor. That is the fact this module
is built on.

Two things it does, both for the runtime's activity pump only:

    setup(i2c, odr_hz)   reconfigure once at boot: ±2 g, the given output
                         data rate, and the FIFO in headerless accel-only
                         mode, so samples pile up on the chip between
                         reads and nothing has to poll at 400 Hz
    read_fifo(i2c, buf)  drain whole frames into buf; returns the byte
                         count (a multiple of FRAME). Each frame is
                         <hhh: x, y, z in LSB, LSB_PER_G per g at ±2 g

Register map (BMI270 datasheet, rev 1.3):
    0x00 CHIP_ID        0x24
    0x24 FIFO_LENGTH_0  bytes in the FIFO, low byte
    0x25 FIFO_LENGTH_1  ...high bits [5:0]
    0x26 FIFO_DATA      burst-read from here
    0x40 ACC_CONF       [7] filter_perf  [6:4] bwp  [3:0] odr
    0x41 ACC_RANGE      0 = ±2 g
    0x45 FIFO_DOWNS     [7] acc filtered data  [6:4] acc downsampling
    0x48 FIFO_CONFIG_0  [1] sensortime frame  [0] stop on full
    0x49 FIFO_CONFIG_1  [7] gyr  [6] acc  [5] aux  [4] header  [3:0] tags
    0x7C PWR_CONF       [0] adv_power_save — must be 0 for filter_perf
    0x7D PWR_CTRL       [2] acc_en
    0x7E CMD            0xB0 = flush the FIFO

The chip's init firmware is already loaded — M5.begin() did that — which
is why this file is thirty lines and not the Bosch driver. The M5 driver
keeps its handle on the bus and will occasionally NACK us (imu_viz saw a
few per minute); the pump treats a bus error as a skipped block.
Everything below the docstring is unverified on hardware as of 2026-09-17
except the ACC_CONF / ACC_RANGE writes and the data format, which
imu_viz exercised; the FIFO path is from the datasheet.
"""

import time

ADDR = 0x69
CHIP_ID = 0x24
FRAME = 6                   # bytes per headerless accel frame
LSB_PER_G = 16384.0         # at ±2 g

_REG_CHIP_ID = 0x00
_REG_FIFO_LENGTH = 0x24
_REG_FIFO_DATA = 0x26
_REG_ACC_CONF = 0x40
_REG_ACC_RANGE = 0x41
_REG_FIFO_DOWNS = 0x45
_REG_FIFO_CONFIG_0 = 0x48
_REG_FIFO_CONFIG_1 = 0x49
_REG_PWR_CONF = 0x7C
_REG_PWR_CTRL = 0x7D
_REG_CMD = 0x7E

ODR = {100: 0x08, 200: 0x09, 400: 0x0A, 800: 0x0B, 1600: 0x0C}


def _w(i2c, reg, val):
    i2c.writeto_mem(ADDR, reg, bytes([val]))


def _r(i2c, reg):
    return i2c.readfrom_mem(ADDR, reg, 1)[0]


def setup(i2c, odr_hz=400):
    """Reconfigure the running chip. Raises OSError if it is not there."""
    if _r(i2c, _REG_CHIP_ID) != CHIP_ID:
        raise OSError("BMI270 not found at 0x{:02x}".format(ADDR))
    pc = _r(i2c, _REG_PWR_CONF)
    if pc & 0x01:                                   # power save forbids filter_perf
        _w(i2c, _REG_PWR_CONF, pc & ~0x01)
    if not _r(i2c, _REG_PWR_CTRL) & 0x04:
        _w(i2c, _REG_PWR_CTRL, _r(i2c, _REG_PWR_CTRL) | 0x04)
    _w(i2c, _REG_ACC_CONF, 0xA0 | ODR[odr_hz])      # filter_perf, bwp normal
    _w(i2c, _REG_ACC_RANGE, 0x00)                   # ±2 g
    _w(i2c, _REG_FIFO_DOWNS, 0x88)                  # filtered data, no downsampling
    _w(i2c, _REG_FIFO_CONFIG_0, 0x00)               # no sensortime, overwrite when full
    _w(i2c, _REG_FIFO_CONFIG_1, 0x40)               # headerless, accel only
    _w(i2c, _REG_CMD, 0xB0)                         # flush
    time.sleep_ms(50)
    return "acc_conf={:02x} range={:02x} fifo={:02x}/{:02x}".format(
        _r(i2c, _REG_ACC_CONF), _r(i2c, _REG_ACC_RANGE),
        _r(i2c, _REG_FIFO_CONFIG_0), _r(i2c, _REG_FIFO_CONFIG_1))


def fifo_length(i2c):
    d = i2c.readfrom_mem(ADDR, _REG_FIFO_LENGTH, 2)
    return d[0] | ((d[1] & 0x3F) << 8)


def read_fifo(i2c, buf):
    """Drain whole frames into buf. Returns bytes read, a multiple of
    FRAME, at most len(buf); what does not fit waits for the next call."""
    n = fifo_length(i2c)
    n -= n % FRAME
    if n > len(buf):
        n = len(buf) - len(buf) % FRAME
    if n:
        i2c.readfrom_mem_into(ADDR, _REG_FIFO_DATA, memoryview(buf)[:n])
    return n
