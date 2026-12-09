# desk / logging — the same body, an instinct that only writes

The condition to run FIRST, for a day or a week: no moving, no learning,
no reflection. It exists so the learning desk's guessed thresholds can be
read off a real working pattern. See `seed_experience.md` for how.

## What it shares, and what is its own

    main.py, lib/, recipes.py, tune.py, embodiment.md   → symlinks to ../
    seed_instinct.py      the logging instinct (its own)
    character.md          a desk that watches and writes
    seed_experience.md    how to read the thresholds off the log
    smoke_logging.py      the instinct against a stubbed body, CPython

The body is identical to the learning desk's, so a board flashed for one
runs the other — the spine sends the seed per session (kata_master's
rule: conditions that differ only in seed and prompts share a flash).
The symlinks are the kata_master convention for shared files made
explicit; when this condition is frozen for a study, replace them with
copies.

## Running

    flash creatures/desk --wifi <profile>          # once; same body
    spine creatures/desk/logging --max-reflections 0
    python creatures/desk/logging/smoke_logging.py

`--max-reflections 0` is belt and braces: the instinct never calls
`reflect()`, so the soul would not run anyway.

## What the log looks like

    09:02 arrived — 14h away | range 61cm | desk 72cm (sitting)
    09:03 working — act 6.8mg (peak 14.2, floor 0.31) | present
    09:03 min(1m) | present 100% | working 40% busy 55% | range 58-64cm (echo 100%) | desk 72cm | peak max 22.1 mean 6.30 | floor 0.31 | <1:120 1-3:310 3-10:480 10-30:270 >30:20 | 400Hz
    09:31 desk 72cm → 110cm — their hand (12s, present, standing)
    09:47 idle — after 44m working | act 2.1mg
    09:52 left — after 50m here | range no echo | desk 110cm (standing)
    10:02 hour | present 52m | working 41m | their moves 1 | taps 0 | ...
    22:00 day 2026-09-17 closed | present 7h10m over 6 visit(s) ... — no reflection: this instinct only writes

Every minute line's histogram is the 0.3 s vibration peak binned at
1 / 3 / 10 / 30 mg; `busy%` is what ACT_MG (5) makes of that minute, so
the guess can be checked against the distribution it is guessing about.
