# desk — plan for Monday's fresh start (for discussion, nothing built)

Written 2026-12-11. 9–11 December stay as baseline data (condition_3 as it
ran). Monday starts a fresh condition from a new seed, tested on those days
with tools/replay_instinct.py first.

## Baseline: how the running instinct reads the recorded days

tools/replay_instinct.py, soul v3 (my seed scores the same on presence):

| day | absences >= 1 min (camera) | written as "left" | missed | false "left" |
|---|---|---|---|---|
| Wed 9  | 15 | 13 (87%) | 110 s, 195 s | 1 |
| Thu 10 | 11 | 10 (91%) | 61 s | 2 |
| Fri 11 | 11 | 7 (64%) | 76–242 s (incl. 14:56) | 1 |

Causes: presence at 25/22 warm px with no margin (empty desk 19–27 on
Friday, a colleague at the back ~25 px); the gate's leave-hold restarts on
any reading in the dead band; "leaning back" = any warmth + beam > 100 cm.

## 1. Senses (in the instinct; numbers are the soul's to retune)

- **presence** — warmth: back at >= 45 px for 5 s, gone at <= 30 px for
  30 s, nothing in between (the body's day frame uses the same).
  To be tuned on the replay: hit rate on >= 1 min absences, false "left".
- **beam zone** — under 200 cm: something at the desk; over 200 cm or no
  echo: the room (150–200 cm was never read on Thu/Fri).
- **surface** — vibration, 3 s smoothing, active > 8 mg, quiet < 7 mg (the
  body's busy numbers). Gaps under 15 s stay one stretch.
- readings while the desk moves, and 5 s after, are the desk's own: not
  counted.

## 2. The log: events, raw facts > interpretations

An entry opens when one of (present/away, surface active/quiet, beam zone)
changes, and closes as one line with its span and medians:

```
08:34 arrived | warm 112px | beam 64cm | desk 111cm
08:34–08:52 · surface active (16mg | warm 112px | beam 64cm)
08:52–08:53 · surface quiet (6mg | warm 108px | beam 70cm)
08:53–09:10 · surface active, beam far (14mg | warm 98px | beam 290cm)
09:10 left (here 08:34–09:10) | warm 22px | beam 340cm | desk 111cm
09:10–09:12 · away (warm 21px | beam 340cm)
── 09:11 I raised the desk 77→112cm (11s) ──
── 13:55 they lowered the desk 111→77cm ──
```

- span start–end, no durations; distances in cm; no suffixes
- an absence is its own entry, however short (a 1-minute break shows)
- own acts and their moves are marked inline, between entries
- open questions: a minimum entry length (e.g. 20 s) so a flicker does not
  make a line; an hour line (sat/stood minutes) or none at all

## 3. The rule (elementary) — decided 2026-12-11

- It acts ONLY when they have been away more than a minute: gone is
  confirmed after 30 s (<= 30 warm px), and the move starts then, so a
  1-minute break comes back to a desk that has arrived (sit<->stand takes
  10–12 s, ~3 cm/s).
- Up OR down, from the recent data: over the last 60 minutes they were
  PRESENT, sat more than stood by > 10 min -> standing height; stood more
  than sat by > 10 min -> sitting height; otherwise leave it. Never move
  to where it already is; one move per absence.
- Heights: their own last sitting and standing heights (by hand), 77 and
  112 to start.
- Nothing while they are present (the body allows it; the seed does not).
- These numbers (60 min, 10 min, 1 min) are the soul's to retune — it is
  expected to learn their behaviour by weekday, time of day and any other
  hint it finds.

On the recorded days (camera breaks > 1 min, 36 in three days) this rule
would act at 26: 17 up, 9 down, ~9 a day. Wednesday afternoon (sat 12–17
with many short breaks) would get 10 invitations to stand in a row.
Open: leave the back-off to the soul, or one guard in the seed (an undone
move -> no move for an hour).

### What the log must carry for that learning
- each day starts with its weekday and date (a calendar fact)
- every act with its context: time, how long they had been present, the
  last 60 min as sat/stood minutes, height before -> after
- the outcome as raw facts: when they came back, whether and when they
  changed the height after that
- a day line at the end of the day, raw facts (at the desk from–to,
  absences by length, sat/stood, moves and what followed)

### Reflection
Daily only, in the evening, as now. The soul sees the journal since its
last reflection; what it wants to keep beyond that it must write into its
experience file (its only long-term memory; `mem` dies with a reboot).
Later, not now: a weekly reflection over the week's full journals
(~2000 lines, ~30k tokens), and a monthly one over the weeks.

Beyond this investigation (noted 2026-12-11): the reflection is one model
call today — the soul can read, not run anything. It could get tools:
read-only journal tools in the spine (the SDK's tool runner; on this
machine, scoped to the soul's OWN records — never camera, keyboard or
thermal frames), optionally code execution for statistics. MCP only pays
off if several clients (soul + Claude Code) share the tools. Every tool
call would have to be saved for rerun/dry_reflect to reproduce.

## 4. What the soul gets on day one

- embodiment: condition_3's (evening summons with weekday + date only,
  "an office in the Netherlands", body rules)
- character: open — the current one ("what this person welcomes") is the
  assistant; it stays unless decided otherwise
- experience: open question how much. The current seed experience holds
  measured numbers, "what they want" from NEXT.md and sit/stand guidance.
  Candidate: only the body's facts and the senses' measured ranges.

## 5. Acceptance before Monday (on the replay)

- >= 95% of camera absences > 1 min written as "left" within 30 s of the
  1-minute mark, <= 1 false "left" a day, on all three days
- no would-be move while the camera saw them at the desk
- lines per hour: to be agreed (the soul asked for far fewer than 70)
- the harness to gain: surface entries scored against the keyboard
  (input.csv), lines per hour

## 6. Order

1. agree this plan
2. write the seed, iterate on the replay until section 5 holds
3. smoke test, then a new condition folder (fresh session, no --resume)
4. Monday morning: flash nothing (the body is unchanged), start the spine
