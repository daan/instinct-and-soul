"""
h10.py — the Polar H10, through the polar_h10 library (lib/polar_h10, from
Daniel's CoreS3 H10 dashboard, which connects reliably on this hardware).

One connection carries both:
  heart rate   bpm + RR intervals (standard HR service)
  chest ACC    50 Hz accelerometer (Polar PMD) -> breathing, via
               polar_h10.resp.RespirationEstimator

The link is PAIRED (the H10's PMD service refuses an unencrypted link) and
uses a larger MTU, exactly as the dashboard does.

    h = H10()
    asyncio.create_task(h.run())         # scans, connects, reconnects forever
    h.connected, h.bpm, h.name
    h.breath_per_min, h.breath_wave, h.breath_amp   # from the chest
    h.on_rr = lambda rr_ms, t_ms: ...    # once per beat
    h.on_state = lambda text: ...        # "scanning", "connecting", ...
"""
import time
import asyncio

from polar_h10.central import find_h10, PolarH10
from polar_h10.resp import RespirationEstimator

ACC_RATE = 50


class H10:
    def __init__(self, name="Polar H10"):
        self.want = name
        self.name = None
        self.connected = False
        self.bpm = None
        self.contact = None
        self.last_ms = None
        self.beats = 0
        self.breath_per_min = None
        self.breath_wave = 0.0
        self.breath_amp = 0.0
        self.wave_q = []        # band-passed chest samples, oldest first (50 Hz)
        self.acc_log = None     # open file: raw chest samples are written here
        self.on_rr = None
        self.on_state = None

    def _say(self, text):
        print("h10:", text)
        if self.on_state:
            try:
                self.on_state(text)
            except Exception as e:
                print("h10: on_state:", e)

    async def _hr_loop(self, h):
        while True:
            hr = await h.read_hr()
            now = time.ticks_ms()
            self.last_ms = now
            self.bpm = hr["bpm"]
            self.contact = hr.get("contact")
            rrs = [int(r) for r in hr.get("rr_ms", [])]
            t = now - sum(rrs)
            for rr in rrs:
                t += rr
                self.beats += 1
                if self.on_rr:
                    self.on_rr(rr, t)

    async def _acc_loop(self, h):
        est = RespirationEstimator(fs=ACC_RATE)
        while True:
            out = await h.read_frame(fs=ACC_RATE)
            q = self.wave_q
            now = time.ticks_ms()
            smp = out["samples"]
            log = self.acc_log
            for i, (x, y, z) in enumerate(smp):
                est.feed(x, y, z)
                q.append(est.wave)
                if log:
                    # the frame ends about now; samples are 20 ms apart
                    log.write("{},{},{},{},{:.2f},{}\n".format(
                        now - (len(smp) - 1 - i) * 20, x, y, z, est.wave, est.axis))
            if log:
                log.flush()
            if len(q) > 250:                     # nobody is listening: cap it
                del q[:len(q) - 250]
            self.breath_per_min = est.rate_bpm
            self.breath_wave = est.wave
            self.breath_amp = est.amp

    async def _watch(self):
        # the strap went quiet: no HR for 8 s -> drop the link and reconnect
        while True:
            await asyncio.sleep_ms(2000)
            if self.last_ms and time.ticks_diff(time.ticks_ms(), self.last_ms) > 8000:
                raise OSError("no data for 8 s")

    async def run(self):
        while True:
            self.connected, self.bpm, self.breath_per_min = False, None, None
            try:
                self._say("scanning")
                dev = await find_h10(timeout_ms=10000, name_prefix=self.want)
                if dev is None:
                    await asyncio.sleep(2)
                    continue
                self._say("connecting")
                async with PolarH10(dev, acc=True, hr=True) as h:
                    self._say("starting chest ACC")
                    await h.start_acc(sample_rate=ACC_RATE, range_g=8)
                    self.connected = True
                    self.last_ms = time.ticks_ms()
                    self._say("connected")
                    tasks = [asyncio.create_task(self._hr_loop(h)),
                             asyncio.create_task(self._acc_loop(h)),
                             asyncio.create_task(self._watch())]
                    try:
                        await asyncio.gather(*tasks)
                    finally:
                        for t in tasks:
                            t.cancel()
            except Exception as e:
                self._say("lost ({})".format(repr(e)[:40]))
            self.connected, self.bpm = False, None
            await asyncio.sleep(2)
