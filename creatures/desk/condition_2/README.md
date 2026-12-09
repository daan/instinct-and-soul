# desk / condition_2 — always standing when they are away

The policy that followed the baseline. A minute after the person leaves
(beam reads nobody, PIR quiet), the desk rises to the standing height,
1100 mm, if it is not already there — after every absence, however short
the visit before it. It never lowers itself: sitting, 850 mm, is the
person's own move. No learning, no reflection.

Differs from condition_1 in three lines of the seed: the target is always
`STAND_MM` instead of "the other height", `PRESENT_MIN_S` is 0 instead of
300, and a desk already standing is left alone.

## What it shares, and what is its own

    main.py, lib/, recipes.py, tune.py, embodiment.md   → symlinks to ../
    seed_instinct.py      the instinct (its own)
    character.md          a desk that greets them standing
    seed_experience.md    the rule exactly, and what to read off a day
    smoke_condition_2.py  the instinct against a stubbed body, CPython

## Running

    spine creatures/desk/condition_2 --max-reflections 0
    python creatures/desk/tools/ground_truth.py
    python creatures/desk/condition_2/smoke_condition_2.py

The board needs no reflash to change condition: the body is the same and
the spine sends the seed.

## What the log looks like

    09:52 left — after 50m here | range no echo | desk 85cm (sitting)
    09:52 moving the desk 85cm → 110cm — they sat 50m and have been away 1m (standing while they are away; move 1 today)
    09:53 I raised the desk 85cm → 110cm (arrived, 8s; my sense felt 39.2mg of it)
    10:04 back — 12m away — desk at 110cm (I put it there; was 85cm) | range 60cm
    10:31 they moved the desk 110cm → 85cm (present, sitting)
    10:31 ...my open invitation is moot now
    11:15 left — after 71m here | range no echo | desk 85cm (sitting)
    11:15 moving the desk 85cm → 110cm — ...
    12:40 left — after 20m here | range no echo | desk 110cm (standing) — already standing, nothing for me to do
