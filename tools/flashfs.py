#!/usr/bin/env python3
"""
flashfs.py — get at a MicroPython board's files through the ROM bootloader,
when the firmware on it will not let you in (frozen, reboot loop, ...).

The chip's download mode runs before MicroPython, so nothing on the board
can block it. esptool reads the raw file-system partition; this script
opens it on the laptop (LittleFS or FAT), lets you copy files out and put
files in, and writes ONLY that partition back. Everything else on the
board's file system is kept.

Download mode on a CoreS3: hold the reset button ~3 s until the green LED
lights. (StickS3 / most ESP32-S3: hold G0/BOOT while plugging in.)

  uv run --no-project --with esptool --with littlefs-python --with pyfatfs \\
      python tools/flashfs.py pull  OUT_DIR                 # read + list + copy all files out
  uv run ... python tools/flashfs.py push  OUT_DIR  local:remote [local:remote ...] [--rm remote]
                                                           # re-read, change, write back

`push` re-reads the partition right before changing it, so nothing written
since the pull is lost. Paths on the board are as MicroPython sees them
under its root, e.g. main.py, lib/h10.py (no /flash prefix).
"""
import argparse
import glob
import os
import struct
import subprocess
import sys
import tempfile


def esptool(port, *args):
    cmd = [sys.executable, "-m", "esptool", "--port", port, "--before",
           "no-reset", "--after", "no-reset"] + list(args)
    print("$", " ".join(cmd[2:]))
    subprocess.run(cmd, check=True)


def find_port(given):
    if given:
        return given
    ports = sorted(glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/ttyACM*"))
    if not ports:
        sys.exit("no port found — is the board in download mode and plugged in?")
    return ports[0]


def read_partitions(port, tmp):
    pt = os.path.join(tmp, "pt.bin")
    esptool(port, "read-flash", "0x8000", "0xC00", pt)
    data = open(pt, "rb").read()
    parts = []
    for i in range(0, len(data), 32):
        e = data[i:i + 32]
        if e[:2] != b"\xAA\x50":
            continue
        ptype, sub, off, size = struct.unpack("<BBII", e[2:12])
        name = e[12:28].split(b"\0")[0].decode(errors="replace")
        parts.append((name, ptype, sub, off, size))
    return parts


def pick_fs(parts):
    # data partitions: 0x81 fat, 0x82 spiffs, 0x83 littlefs; MicroPython calls it vfs
    cands = [p for p in parts if p[1] == 1 and p[2] in (0x81, 0x82, 0x83)]
    for want in ("vfs", "ffat", "fs", "storage"):   # UIFlow2: vfs = /flash, sys = its images
        for p in cands:
            if p[0] == want:
                return p
    if not cands:
        sys.exit("no file-system partition in: {}".format(parts))
    return max(cands, key=lambda p: p[4])


class FS:
    """A file-system image, LittleFS or FAT, as a dict-like of paths."""

    def __init__(self, img_path, size):
        self.path, self.size = img_path, size
        raw = open(img_path, "rb").read(8192)
        if b"littlefs" in raw[:64] or b"littlefs" in raw[4096:4096 + 64]:
            self.kind = "littlefs"
            import littlefs
            self.lfs = littlefs.LittleFS(block_size=4096, block_count=size // 4096,
                                         mount=False)
            with open(img_path, "rb") as f:
                self.lfs.context.buffer = bytearray(f.read())
            self.lfs.mount()
        elif raw[510:512] == b"\x55\xAA" or raw[4096 + 510:4096 + 512] == b"\x55\xAA":
            self.kind = "fat"
            from pyfatfs.PyFatFS import PyFatFS
            self.fat = PyFatFS(img_path, read_only=False)
        else:
            sys.exit("unknown file system (neither LittleFS nor FAT)")

    def walk(self):
        if self.kind == "littlefs":
            for root, dirs, files in self.lfs.walk("/"):
                for f in files:
                    yield (root.rstrip("/") + "/" + f).lstrip("/")
        else:
            for root, dirs, files in _fat_walk(self.fat, "/"):
                for f in files:
                    yield (root.rstrip("/") + "/" + f).lstrip("/")

    def read(self, p):
        if self.kind == "littlefs":
            with self.lfs.open(p, "rb") as f:
                return f.read()
        with self.fat.open("/" + p, "rb") as f:
            return f.read()

    def write(self, p, data):
        d = os.path.dirname(p)
        if self.kind == "littlefs":
            if d:
                try:
                    self.lfs.makedirs(d, exist_ok=True)
                except TypeError:
                    try:
                        self.lfs.mkdir(d)
                    except Exception:
                        pass
            with self.lfs.open(p, "wb") as f:
                f.write(data)
        else:
            if d:
                self.fat.makedirs("/" + d, recreate=True)
            with self.fat.open("/" + p, "wb") as f:
                f.write(data)

    def remove(self, p):
        if self.kind == "littlefs":
            self.lfs.remove(p)
        else:
            self.fat.remove("/" + p)

    def save(self):
        if self.kind == "littlefs":
            with open(self.path, "wb") as f:
                f.write(self.lfs.context.buffer)
        else:
            self.fat.close()


def _fat_walk(fat, top):
    dirs, files = [], []
    for name in fat.listdir(top):
        full = top.rstrip("/") + "/" + name
        (dirs if fat.isdir(full) else files).append(name)
    yield top, dirs, files
    for d in dirs:
        yield from _fat_walk(fat, top.rstrip("/") + "/" + d)


def pull_image(port, tmp):
    parts = read_partitions(port, tmp)
    for p in parts:
        print("  partition {:<10} type {} sub 0x{:02x} @0x{:06x} {:>8} KB".format(
            p[0], p[1], p[2], p[3], p[4] // 1024))
    name, _, _, off, size = pick_fs(parts)
    img = os.path.join(tmp, "fs.bin")
    esptool(port, "read-flash", hex(off), hex(size), img)
    return img, off, size


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("pull", "push"))
    ap.add_argument("out_dir")
    ap.add_argument("files", nargs="*", help="local:remote pairs to put in (push)")
    ap.add_argument("--rm", action="append", default=[], help="remote path to delete (push)")
    ap.add_argument("--port")
    a = ap.parse_args()
    port = find_port(a.port)
    os.makedirs(a.out_dir, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        img, off, size = pull_image(port, tmp)
        fs = FS(img, size)
        print("file system:", fs.kind)
        names = sorted(fs.walk())
        stamp = "before" if a.cmd == "push" else "files"
        dest = os.path.join(a.out_dir, stamp)
        for n in names:
            data = fs.read(n)
            out = os.path.join(dest, n)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            open(out, "wb").write(data)
            print("  {:>8}  {}".format(len(data), n))
        print("copied {} files to {}".format(len(names), dest))
        if a.cmd == "pull":
            return
        for r in a.rm:
            fs.remove(r)
            print("  removed", r)
        for pair in a.files:
            local, remote = pair.split(":", 1)
            fs.write(remote, open(local, "rb").read())
            print("  put", local, "->", remote)
        fs.save()
        esptool(port, "write-flash", hex(off), img)
        print("written back. Press reset (or power-cycle) to boot normally.")


if __name__ == "__main__":
    main()
