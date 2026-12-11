"""rerun_reflection.py — run a FAILED reflection again, and keep its answer.

When a reflection fails (a bad API key, a timeout), the spine has already
saved the exact prompt it meant to send. This sends that prompt again — same
system text (the session's embodiment.md), same journal, instinct and
experience — and writes the answer into the SAME session the way the spine
would have: a new instinct and experience version and a reflection record
(marked "rerun_of"), plus an UPDATE / NO UPDATE line in journal.log. Then

    spine <creature> --resume

starts the next session from the soul's rewrite, because --resume takes the
newest instinct and experience of the last session.

    .venv/bin/python tools/rerun_reflection.py creatures/desk/condition_3/logs/20261210_120421
    .venv/bin/python tools/rerun_reflection.py <session> --n 1 --llm sonnet --dry-run

Without --n it reruns the last failed reflection. --dry-run prints the answer
and writes nothing. It refuses a session whose spine is still running: stop
the spine first, or the two would number their versions over each other.
"""
import argparse
import asyncio
import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from instinct_and_soul.llm import load_llm                      # noqa: E402
from instinct_and_soul.reflection import extract_xml_tag        # noqa: E402


def versions(sess, sub, ext):
    out = []
    for p in glob.glob(os.path.join(sess, sub, "*." + ext)):
        try:
            out.append(int(os.path.basename(p).rsplit("_v", 1)[1].split(".")[0]))
        except (IndexError, ValueError):
            pass
    return max(out) if out else 0


def spine_running(sess):
    """A spine on this creature? (its command line names the creature dir)"""
    creature = os.path.relpath(os.path.dirname(os.path.dirname(os.path.abspath(sess))), ROOT)
    try:
        for pid in os.listdir("/proc"):
            if pid.isdigit():
                try:
                    cmd = open("/proc/%s/cmdline" % pid, "rb").read().split(b"\0")
                except OSError:
                    continue
                args = [c.decode(errors="replace") for c in cmd if c]
                if any(a.endswith("/spine") or a == "spine" for a in args[:2]) and \
                        any(creature.rstrip("/") in a for a in args):
                    return pid
    except OSError:
        pass
    return None


async def main_async(a):
    sess = os.path.abspath(a.session)
    recs = []
    for p in sorted(glob.glob(os.path.join(sess, "reflections", "*.json"))):
        d = json.load(open(p))
        recs.append((p, d))
    if a.n is not None:
        pick = [r for r in recs if r[1].get("n") == a.n and r[1].get("failed")]
    else:
        pick = [r for r in recs if r[1].get("failed")][-1:]
    if not pick:
        sys.exit("no failed reflection{} in {}".format(
            "" if a.n is None else " n=%d" % a.n, sess))
    path, rec = pick[0]
    if not a.dry_run:
        pid = spine_running(sess)
        if pid:
            sys.exit("a spine for this creature is still running (pid {}) — stop it first".format(pid))

    system = open(os.path.join(sess, "embodiment.md")).read()
    llm, info = load_llm(a.llm)
    print("rerunning reflection n={} ({}, trigger {}, instinct v{} in) with {}".format(
        rec["n"], os.path.basename(path), rec.get("trigger"), rec["instinct_version_in"],
        info.get("model")))
    t0 = time.time()
    r = await llm.call(system, rec["prompt"])
    secs = time.time() - t0
    text = r["text"]
    intent = (extract_xml_tag(text, "intent") or "").strip()
    instinct = extract_xml_tag(text, "instinct")
    experience = extract_xml_tag(text, "experience")
    stop = str(r.get("stop_reason") or "")
    print("answered in {:.0f}s, {} tokens out, stop: {}".format(
        secs, r["usage"].get("output_tokens"), stop or "?"))
    if "max_tokens" in stop or stop == "length":
        print("WARNING: the answer hit the output cap and was CUT OFF — a missing <experience> "
              "or <instinct> means truncated, not unchanged. Raise max_output_tokens in "
              ".config/config.toml [llm] and run again.")
    print("\nINTENT: {}\n".format(intent or "(none)"))
    if instinct is not None:
        try:
            compile(instinct, "<instinct>", "exec")
            print("instinct: rewritten ({} lines), compiles".format(instinct.count("\n") + 1))
        except SyntaxError as e:
            print("instinct: rewritten but DOES NOT COMPILE: {} — not saved".format(e))
            instinct = None
    else:
        print("instinct: unchanged")
    print("experience: {}".format("rewritten" if experience is not None else "unchanged"))
    if a.dry_run:
        print("\n(dry run: nothing written)")
        return

    t_ms = int(time.time() * 1000)
    name = lambda n, ext: "{:08d}_v{:03d}.{}".format(t_ms, n, ext)
    out = dict(rec)
    out.pop("error", None)
    out.update({"failed": False, "rerun_of": rec["n"], "rerun_at": time.time(),
                "rerun_llm": info, "n": versions(sess, "reflections", "json") + 1,
                "ts": time.time(), "gen_seconds": round(secs, 1), "intent": intent,
                "instinct_changed": instinct is not None,
                "experience_changed": experience is not None,
                "usage": r["usage"], "stop_reason": r.get("stop_reason"), "response": text})
    if instinct is not None:
        iv = versions(sess, "instinct", "py") + 1
        open(os.path.join(sess, "instinct", name(iv, "py")), "w").write(instinct)
        out["instinct_version_out"] = iv
        print("wrote instinct v{}".format(iv))
    if experience is not None:
        ev = versions(sess, "experience", "md") + 1
        open(os.path.join(sess, "experience", name(ev, "md")), "w").write(experience)
        out["experience_version_out"] = ev
        print("wrote experience v{}".format(ev))
    with open(os.path.join(sess, "reflections", name(out["n"], "json")), "w") as f:
        json.dump(out, f, indent=2)
    with open(os.path.join(sess, "journal.log"), "a") as f:
        f.write("{}  rerun {}: {} (reflection n={} rerun {})\n".format(
            time.strftime("%H:%M:%S"), "UPDATE" if instinct is not None else "NO UPDATE",
            intent, rec["n"], time.strftime("%Y-%m-%d %H:%M")))
    print("\nnext: spine {} --resume".format(
        os.path.relpath(os.path.dirname(os.path.dirname(sess)), ROOT)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("session", help="a session dir, e.g. creatures/desk/condition_3/logs/20261210_120421")
    ap.add_argument("--n", type=int, help="the failed reflection's number (default: the last failed one)")
    ap.add_argument("--llm", default=None, help="an LLM profile (.config/llm/<name>.toml); default: config.toml")
    ap.add_argument("--dry-run", action="store_true", help="print the answer, write nothing")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
