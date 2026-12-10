# desk / condition_3 — standing when they are away, thinking twice a day

The first desk condition that learns. It starts from condition 2's rule
with condition 1's guard: when they have been present five minutes and
then leave, the desk rises to standing (1110 mm) a minute later, if it is
not there already. It never lowers itself.

What is new (2026-12-10):

- **It thinks at lunch and in the evening.** `reflect = "per_daypart"` in
  creature.toml: the runtime's day frame (main.py, `DAY_FRAME`) writes
  `DAY: lunch` / `DAY: evening` once an absence of 20 minutes that began
  in the lunch window (11:30–14:00) or after 17:00 is reached (or by
  20:00 if they are away), and the spine summons the soul on those lines.
  The instinct's own `reflect()` is only journalled. A rewrite therefore
  lands while they are away.
- **Presence is warmth**: the thermal camera, `Thermal.warm_px()` at 25 /
  22 px (tools/thermal_eval.py, 2026-12-09: 99.5% hits, 0.2% false).
- **The report is an event trace** (NEXT.md): a line whenever the work
  changes — `· typing 14m`, `· pause 40s`, `· still 6m`, `· leaning back
  2m` — dated by when the change began, with the desk's own moves marked
  in the same stream (`── I raised the desk ... — they were still ──`).
  Readings while the desk moves (and 5 s after) are not counted.
- **Roll-ups lead with the rhythm**: sat / stood, the longest unbroken
  stretch of each, then typing, pauses, moves — "the day so far" when an
  absence reaches 15 minutes, so it is in the journal when the soul is
  summoned.
- **The body's rules changed** (main.py): never start a move while the
  surface is busy (the person's hard rule); limits 740..1130 mm; moves
  while present are ALLOWED. The seed itself still only moves while they
  are away; whether to move while they are there is left to the soul.

## What it shares, and what is its own

    main.py, lib/, recipes.py, tune.py, embodiment.md   → symlinks to ../
    seed_instinct.py      the instinct (its own)
    character.md          a desk that wants a rhythm, finds its moments
    seed_experience.md    the rule, the senses' numbers, what they want,
                          sit/stand background, an empty picture of the day
    creature.toml         cores3 + reflect = "per_daypart"
    smoke_condition_3.py  the instinct against a stubbed body, CPython

## Running

    flash creatures/desk --wifi deskap                  # once; same body
    spine creatures/desk/condition_3                    # first day
    spine creatures/desk/condition_3 --resume           # later days: inherit
    python creatures/desk/tools/ground_truth.py         # beside it, all day
    python creatures/desk/condition_3/smoke_condition_3.py
