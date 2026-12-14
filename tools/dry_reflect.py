"""dry_reflect.py — ask the soul to reflect on a live session NOW, as a test.

Builds the reflection prompt the spine would build at this moment — the
session's character, its current experience and instinct, and every journal
line so far — sends it to the model, and prints what the soul concludes.
NOTHING is deployed and the session is not touched: the answer goes to
sim_out/dry_reflect/ (gitignored). Safe while the spine is running.

    .venv/bin/python tools/dry_reflect.py creatures/desk/condition_3/logs/20261211_090141
    .venv/bin/python tools/dry_reflect.py <session> --trigger "DAY: lunch (Friday 2026-12-11) — ..."
    .venv/bin/python tools/dry_reflect.py <session> --llm sonnet --grep colleague,lean
    .venv/bin/python tools/dry_reflect.py <session> --embodiment creatures/desk/condition_3/embodiment.md

--trigger appends one line at the end, as the body's summons would be.
--grep prints the lines of the answer that mention any of these words.

Approximation: journal.log stamps lines with the spine's clock (HH:MM:SS);
the spine's own buffer has the exact arrival times. The content is the same.
"""
import argparse
import asyncio
import datetime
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

LINE = re.compile(r"^(\d\d):(\d\d):(\d\d)  v\d+ (.*)$")


def newest(sess, sub, ext):
    files = sorted(glob.glob(os.path.join(sess, sub, "*." + ext)))
    return open(files[-1]).read() if files else None


def messages(sess, since_ts):
    """Journal lines after the last reflection, as the spine's buffer holds them."""
    day = datetime.datetime.strptime(os.path.basename(sess.rstrip("/"))[:8], "%Y%m%d")
    out, prev = [], None
    for raw in open(os.path.join(sess, "journal.log"), errors="replace"):
        m = LINE.match(raw.rstrip("\n"))
        if not m:
            continue
        h, mi, s, text = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
        t = day.replace(hour=h, minute=mi, second=s).timestamp()
        if prev is not None and t < prev - 43200:      # past midnight
            day += datetime.timedelta(days=1)
            t += 86400
        prev = t
        if t > since_ts:
            out.append((t, text))
    return out


async def main_async(a):
    sess = os.path.abspath(a.session)
    character = open(os.path.join(sess, "character.md")).read()
    system = open(a.embodiment or os.path.join(sess, "embodiment.md")).read()
    experience = newest(sess, "experience", "md")
    instinct = newest(sess, "instinct", "py")
    last = 0.0
    for p in glob.glob(os.path.join(sess, "reflections", "*.json")):
        d = json.load(open(p))
        if not d.get("failed"):
            last = max(last, d.get("ts", 0.0))
    msgs = messages(sess, last)
    if a.trigger:
        msgs.append((time.time(), a.trigger))
    body = "\n".join("  [{}] {}".format(t, text) for t, text in msgs)
    prompt = ("<character>{}</character>\n<experience>{}</experience>\n<instinct>{}</instinct>\n"
              "<crashed>false</crashed>\n<messages>\n{}\n</messages>").format(
                  character, experience, instinct, body)

    llm, info = load_llm(a.llm)
    print("dry reflection on {} — {} journal lines{} — {}".format(
        os.path.basename(sess), len(msgs), " + trigger" if a.trigger else "", info.get("model")))
    t0 = time.time()
    r = await llm.call(system, prompt)
    text = r["text"]
    stop = str(r.get("stop_reason") or "")
    print("answered in {:.0f}s, {} tokens out, stop: {}".format(
        time.time() - t0, r["usage"].get("output_tokens"), stop))
    out_dir = os.path.join(ROOT, "sim_out", "dry_reflect")
    os.makedirs(out_dir, exist_ok=True)
    tag = "{}_{}".format(os.path.basename(sess.rstrip("/")), time.strftime("%H%M%S"))
    open(os.path.join(out_dir, tag + "_prompt.txt"), "w").write(prompt)
    open(os.path.join(out_dir, tag + "_answer.txt"), "w").write(text)

    intent = (extract_xml_tag(text, "intent") or "").strip()
    new_inst = extract_xml_tag(text, "instinct")
    new_exp = extract_xml_tag(text, "experience")
    print("\nINTENT: {}\n".format(intent or "(none)"))
    if new_inst is not None:
        sm = difflib.SequenceMatcher(None, instinct.splitlines(), new_inst.splitlines(), autojunk=False)
        n = sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2 in sm.get_opcodes() if t != "equal")
        print("instinct: would change ~{} lines".format(n))
    else:
        print("instinct: unchanged")
    if new_exp is not None:
        added = [l for l in difflib.unified_diff(experience.splitlines(), new_exp.splitlines(), lineterm="", n=0)
                 if l.startswith("+") and not l.startswith("+++") and l.strip("+ ")]
        print("experience: would change — new or rewritten lines:")
        for l in added[:a.show]:
            print("   " + l[:200])
        if len(added) > a.show:
            print("   ... ({} more)".format(len(added) - a.show))
    else:
        print("experience: unchanged")
    if a.grep:
        words = [w.strip().lower() for w in a.grep.split(",") if w.strip()]
        hits = [l for l in text.splitlines() if any(w in l.lower() for w in words)]
        print("\nmentions of {}: {}".format(", ".join(words), len(hits)))
        for l in hits[:20]:
            print("   " + l.strip()[:220])
    print("\nsaved: sim_out/dry_reflect/{}_answer.txt (and _prompt.txt) — nothing deployed".format(tag))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("session")
    ap.add_argument("--trigger", default=None, help="a last line, e.g. the DAY: summons")
    ap.add_argument("--llm", default=None)
    ap.add_argument("--embodiment", default=None,
                    help="use this embodiment.md instead of the session's copy (to test a body change)")
    ap.add_argument("--grep", default=None, help="comma-separated words to find in the answer")
    ap.add_argument("--show", type=int, default=40, help="how many new experience lines to print")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
