# desk — brief for the next working session (written 2026-12-09)

A hand-over from the pebble sessions of 8–9 December to whoever works on
the desk next. It records decisions and lessons; nothing in it is built
yet unless it says so.

## What the pebble taught this week

1. **What the soul is shown matters more than what it can do.** The
   pebble's souls started building things once each hold was reported
   event by event, with the creature's own acts marked beside what the
   person did next. Tools (`Calc`) were hardly used.
2. **Fixed time steps hide the interesting part.** A 2-second trace could
   not show rhythm, reversals or near-misses. An event trace (a new entry
   whenever the movement changes, each with its duration) could. See
   `creatures/pebble/playful_first/seed_instinct.py`: `kind()`,
   `trace_close()`, `feel()`.
3. **The creature must be able to tell its own doing from the world's.**
   Every act is marked in the trace (`did("x")`). Without it the soul
   cannot judge what worked.
4. **The soul values what it sees most plainly.** The pebble optimised
   hold length because the report led with it. Choose what the desk's
   report leads with on purpose.
5. **Wording steers as much as character.** "Sharpen your eyes" produced
   a creature that experimented on the person; "play comes first" and
   "looking must not cost them anything" produced one that played.
6. **Models differ in temperament.** On identical prompts Opus measured
   and doubted; Gemini added things and believed. `tools/replay.py`
   re-sends saved reflection prompts to another model.

## What the person wants from the desk

- **Hard rule: never move while they are busy.** Busy = activity on the
  surface (typing, mousing: the IMU). This belongs in the body, next to
  MOVE_WHILE_PRESENT, where the soul cannot rewrite it.
- **Preference: move while they are away.** That is today's behaviour.
- **Beyond absence: find pauses and opportune moments.** Not only "left
  the desk" but "stopped typing and looked up". Seeing these is a
  reporting problem first (below). Acting on them while the person is
  present is a later, separate step.
- **Aim: a healthy rhythm of sitting and standing**, as background
  knowledge for the soul, not as a timer. The person has rejected
  anything that behaves like an alarm.
- **Not yet built, agreed in discussion:** movement itself as the
  question (a small step, a pause, then continue), a press as "no", a
  press always stops; height limits and a cap on proposals in the body.

## Proposed order of work

1. **Event trace for the working day.** Today the soul gets presence
   events, one line per minute with percentages, and an hourly summary.
   Replace or supplement the minute lines with entries that start when
   the work changes: typing burst, pause, idle, leaning back (range),
   standing up, leaving — each with its duration. A long stretch of
   steady typing is one entry.
2. **Mark the desk's own moves in that trace**, with the entries before
   and after, and flag readings taken while the desk was moving as its
   own doing (vibration, range and thermal all change with a move).
3. **Test on the recorded days before running live.** Rebuild the trace
   from recorded raw rows, compare the pauses with the webcam ground
   truth (`tools/ground_truth.py`), then give one day's trace to a model
   as a reflection and read what it says about the day. The person can
   mark that picture true or false.
4. **A picture of this person's day** in the experience file, redrawn at
   each reflection: when pauses come, how long, what follows them.
5. Only then: the busy rule in the body, and proposals while present.

## State of the code on branch p2027

- `seed_instinct.py` (the learning desk) now also reflects at midday:
  `MIDDAY_HOUR = 12` (None switches it off). The day ledger runs on; the
  22:00 reflection is unchanged. Checked offline with the smoke scenario
  stopped at 12:25; not yet run on the desk.
- `lib/thermal.py` and `thermal_check.py` were written on the laptop
  before the merge and are probably redundant with the thermal logging
  in `main.py`. Untested on hardware. Remove them if so.
- The pebble's body gained a hardware watchdog with a breadcrumb in RTC
  memory and timeouts on connect/send (`creatures/pebble/_shared/main.py`).
  The desk's `main.py` has neither. The README notes that
  `machine.RTC().datetime(<set>)` disturbs the CoreS3's internal bus, so
  test `RTC().memory()` on the CoreS3 before copying the breadcrumb.

## References to check before citing

- 20 min sitting / 8 standing / 2 moving per half hour: Alan Hedge,
  Cornell ergonomics.
- Sit-to-stand ratio between 1:1 and 1:3: Callaghan, University of
  Waterloo; a 2020 position paper suggests 1:1 as a starting target and
  30–40 minutes at most in one posture.
- Expert statement on the sedentary office: Buckley et al., British
  Journal of Sports Medicine, 2015.
- No Stanford-issued schedule was found; the nearest is a Stanford
  Center on Longevity pilot with ten minutes of standing per hour.
