"""
Run 0_bringup from the laptop without installing anything:

  cd creatures/wrist
  ../../.venv/bin/mpremote mount . exec "exec(open('_shared/run_from_laptop.py').read())"          # starts in OFF
  ../../.venv/bin/mpremote mount . exec "import builtins; builtins.START='breath'; exec(open('_shared/run_from_laptop.py').read())"

Skips the boot window (the laptop is already connected) and reads the
libraries from the laptop. Unplugging USB ends it.
"""
import sys
import os

sys.path.insert(0, "/remote/_shared/lib")
os.chdir("/flash")
import builtins
start = getattr(builtins, "START", "off")
src = open("/remote/0_bringup/main.py").read()
a = src.index("# ── boot: a window")
b = src.index("import asyncio  # noqa")
src = src[:a] + src[b:]
src = src.replace('state = {"mode": "off"', 'state = {"mode": "' + start + '"')
if getattr(builtins, "ACCLOG", False):
    # raw chest samples to /flash/rec/acc.csv: t_ms,x,y,z,wave,axis (mG)
    src = src.replace("h10 = H10()", "h10 = H10()\n"
                      "h10.acc_log = open('/flash/rec/acc.csv', 'w')\n"
                      "h10.acc_log.write('t_ms,x,y,z,wave,axis\\n')")
# no watchdog when run from the laptop: stopping it to copy files must not
# turn into a reset 20 s later
src = src.replace('("watchdog", watchdog_task)', '')
exec(src, {"__name__": "__main__"})
