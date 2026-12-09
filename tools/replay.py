"""replay.py — ask another model the exact question a soul was asked.

Every reflection is saved with its full prompt. This re-sends chosen prompts
(same system text, same journal, same instinct, same experience) to another
model and puts the answers side by side: how long it took, how much it wrote,
whether the code is valid, what it changed and what it decided.

    .venv/bin/python tools/replay.py --llm sonnet \
        creatures/pebble/secret_trace/logs/20261208_155527:1,4,8 \
        creatures/pebble/secret/logs/20261208_151138:2,13

Answers are saved under sim_out/replay/<llm>/ (gitignored). It is one answer
per prompt: nothing is deployed, so later prompts still show the ORIGINAL
soul's history, not this model's.
"""
import argparse
import asyncio
import difflib
import glob
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from instinct_and_soul.llm import load_llm                      # noqa: E402
from instinct_and_soul.reflection import extract_xml_tag        # noqa: E402


def describe(code_in, text):
    code = extract_xml_tag(text, "instinct")
    out = {"intent": (extract_xml_tag(text, "intent") or "").strip(),
           "instinct": bool(code), "experience": bool(extract_xml_tag(text, "experience"))}
    if code:
        try:
            compile(code, "<instinct>", "exec")
            out["compiles"] = True
        except SyntaxError as e:
            out["compiles"] = "NO: {}".format(e)
        sm = difflib.SequenceMatcher(None, code_in.splitlines(),
                                     code.splitlines(), autojunk=False)
        out["lines_changed"] = sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2
                                   in sm.get_opcodes() if t != "equal")
        defs = lambda c: set(re.findall(r"def (\w+)\(", c))
        out["new_defs"] = sorted(defs(code) - defs(code_in))
        m = re.search(r'SECRET = "(.*?)"', code)
        out["secret"] = m.group(1) if m else "(structure changed)"
        out["hint_kept"] = "60 + int(24 * w), 50, 110" in code
    return out


async def one(llm, system, sess, n, out_dir):
    f = glob.glob(os.path.join(sess, "reflections", "*_v{:03d}.json".format(n)))[0]
    d = json.load(open(f))
    vin = d["instinct_version_in"]
    code_in = open(glob.glob(os.path.join(
        sess, "instinct", "*_v{:03d}.py".format(vin)))[0]).read()
    t0 = time.monotonic()
    r = await llm.call(system, d["prompt"])
    secs = time.monotonic() - t0
    tag = "{}_r{}".format(os.path.basename(sess), n)
    with open(os.path.join(out_dir, tag + ".txt"), "w") as fh:
        fh.write(r["text"])
    return {"tag": tag, "n": n,
            "orig": dict(describe(code_in, d["response"]), secs=d["gen_seconds"],
                         out=d["usage"]["output_tokens"]),
            "new": dict(describe(code_in, r["text"]), secs=round(secs, 1),
                        out=r["usage"]["output_tokens"],
                        stop=r.get("stop_reason"))}


async def main_async(args):
    llm, info = load_llm(args.llm)
    out_dir = os.path.join(ROOT, "sim_out", "replay", args.llm)
    os.makedirs(out_dir, exist_ok=True)
    jobs = []
    for spec in args.sessions:
        sess, ns = spec.rsplit(":", 1)
        system = open(os.path.join(sess, "embodiment.md")).read()
        orig = json.load(open(os.path.join(sess, "session.json")))["llm"]["model"]
        for n in ns.split(","):
            jobs.append((orig, one(llm, system, sess, int(n), out_dir)))
    results = await asyncio.gather(*(j[1] for j in jobs), return_exceptions=True)
    for (orig, _), r in zip(jobs, results):
        if isinstance(r, Exception):
            print("FAILED:", repr(r)[:300])
            continue
        print("\n=== {}".format(r["tag"]))
        for who, k in ((orig, "orig"), (info["model"], "new")):
            x = r[k]
            print("  {:<20} {:5.0f}s {:6d} tok | changed {:>3} lines | compiles {} | "
                  "hint kept {} | new defs {}".format(
                      who[:20], x["secs"], x["out"], x.get("lines_changed", "-"),
                      x.get("compiles", "-"), x.get("hint_kept", "-"),
                      x.get("new_defs", "-")))
            print("      secret: {}".format(x.get("secret", "(no new instinct)")[:150]))
            print("      intent: {}".format(x["intent"][:330]))
    json.dump([r for r in results if not isinstance(r, Exception)],
              open(os.path.join(out_dir, "summary.json"), "w"), indent=1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--llm", required=True)
    ap.add_argument("sessions", nargs="+", help="session_dir:1,4,8")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
