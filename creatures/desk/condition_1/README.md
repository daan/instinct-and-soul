# desk / condition_1 — the baseline: two heights, one move per absence

The simplest desk that moves. Sitting 850 mm, standing 1100 mm (the
person's own numbers). When they have been here five minutes and then
the beam has read nobody for one minute with the PIR quiet, the desk
goes to the other height — once, then waits for them to come back and
writes what they did about it. No learning, no reflection.

## What it shares, and what is its own

    main.py, lib/, recipes.py, tune.py, embodiment.md   → symlinks to ../
    seed_instinct.py      the baseline instinct (its own)
    character.md          a desk that answers every absence with the other height
    seed_experience.md    the rule exactly, and what to read off a day
    smoke_condition_1.py  the instinct against a stubbed body, CPython

The body is identical to the learning desk's, so a board flashed for one
runs the other — the spine sends the seed per session. The same body
also prints the ground-truth rows for tools/ground_truth.py; run that
beside this, and every move gets a clip and a verdict.

## Running

    flash creatures/desk --wifi deskap                 # once; same body
    spine creatures/desk/condition_1 --max-reflections 0
    python creatures/desk/condition_1/smoke_condition_1.py

Before the first unattended day: `tune creatures/desk`, then `desk` and
`goto 110` from beside the table — the commanded-move path through the
real-desk adapter was first exercised that way on 2026-10-01.

## What the log looks like

    09:02 arrived | range 61cm | desk 85cm (sitting)
    09:03 working — act 6.8mg (peak 14.2, floor 0.31) | present
    09:03 min(1m) | present 100% | working 40% busy 55% | pir 18% 4/min | range 58-64cm (echo 100%) | desk 85cm | ...
    09:52 left — after 50m here | range no echo | desk 85cm (sitting)
    09:52 moving the desk 85cm → 110cm — they sat 50m and have been away 1m (invite standing; move 1 today)
    09:53 I raised the desk 85cm → 110cm (arrived, 11s; my sense felt 6.2mg of it)
    10:04 back — 12m away — desk at 110cm (I put it there; was 85cm) | range 60cm
    10:14 they kept my height — standing at 110cm for 10m
    11:31 they moved the desk 110cm → 85cm (present, sitting)
    22:00 day 2026-10-01 closed | present 7h10m over 6 visit(s) ... | my moves 5: kept 3, undone 1, cut short 0 | their moves 2 | ... — no reflection: condition 1 does not think
