#!/usr/bin/env python3
"""
Copy the wrist's recordings (/flash/rec/*.csv) to the laptop.

    python creatures/wrist/_shared/pull_recordings.py              # -> 0_bringup/logs/<now>/
    python creatures/wrist/_shared/pull_recordings.py --to some/dir
    python creatures/wrist/_shared/pull_recordings.py --port /dev/cu.usbmodem3101

Connecting stops the running firmware (mpremote interrupts it), so the
recording ends here; reset or replug to start a new one. Nothing is deleted
on the device — it keeps its last 10 files by itself.
"""
import argparse
import datetime
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.join(HERE, "..", "0_bringup", "logs")


def mpremote():
    local = os.path.join(os.path.dirname(sys.executable), "mpremote")
    if os.path.exists(local):
        return local
    venv = os.path.join(HERE, "..", "..", "..", ".venv", "bin", "mpremote")
    if os.path.exists(venv):
        return venv
    return shutil.which("mpremote") or "mpremote"


def run(port, *args):
    cmd = [mpremote()] + (["connect", port] if port else []) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        sys.exit("mpremote failed: {}\n{}".format(" ".join(args), r.stderr.strip()))
    return r.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--to", help="destination folder (default 0_bringup/logs/<now>)")
    ap.add_argument("--port", help="serial port (default: mpremote auto)")
    a = ap.parse_args()

    names = []
    for line in run(a.port, "fs", "ls", ":rec").splitlines():
        parts = line.split()
        if parts and parts[-1].endswith(".csv"):
            names.append((parts[-1], parts[0]))
    if not names:
        sys.exit("no recordings on the device (:rec is empty or missing)")

    dest = a.to or os.path.join(
        DEFAULT_ROOT, datetime.datetime.now().strftime("%Y-%m-%d_%H%M"))
    os.makedirs(dest, exist_ok=True)
    for name, size in sorted(names):
        out = os.path.join(dest, name)
        run(a.port, "fs", "cp", ":rec/" + name, out)
        with open(out) as f:
            rows = sum(1 for _ in f) - 1
        print("  {}  {:>8} bytes  {:>6} rows".format(name, size, rows))
    print("->", os.path.normpath(dest))


if __name__ == "__main__":
    main()
