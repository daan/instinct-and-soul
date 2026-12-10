# pebble — a creature that craves being handled

An M5StickS3 with an M5 Unit-Synth (SAM2695) on the Grove port, lying on a
table. Its only sense is the IMU — being handled, felt from the inside; its
voice is the synth, in the room rather than in the hand, so its own sound
never shakes its sense. The lineage: `touchy-pebble` (motors, efference
trouble) → `sim_creatures/i_want_to_be_touched` (CoreS3 streaming to the PC,
organs 1–5) → here, back on the device, with the runtime patterns of
kata_master and tilt. All of those live under tag `menagerie-2026-09`.

## The series: one body, one seed, the character varies

    _shared/              the body and the shared mind — edit here
      main.py             runtime: wifi, spine link, hot-swap, mem, the frame
      lib/rest.py         THE EPISODE FRAME — the experiment's, see below
      lib/calc.py         mechanisms for the soul (Madgwick, Tremor, Ema, Gate, ...)
      lib/synth.py        SAM2695 over Grove UART (TX = G9)
      embodiment.md       the body, as the soul is told it
      seed_instinct.py    character-free seed: its own hand sense, voice,
                          calls, cause->effect triplets, one roll-up per hold
      seed_experience.md  day one: its body and its first-guess numbers
      creature.toml       device + reflect = "per_episode"
      tune.py, recipes.py bring-up + `restcheck`
      smoke_pebble.py     frame + seed on CPython, scripted life
    held_level/           You crave being handled. You like to be held level,
                          not upside down.
    playful/              You crave being handled. You are playful.
    playful_level/        both traits together
    secret/               the secret game: a hidden way of being held, found
                          by following ticks that speed up when warmer
    secret_trace/         secret + a TRACE of every hold and a picture of
                          the person in the experience file
    held_level_trace/     held_level + the trace (2-second steps), marks
                          for its own acts, first call after 120 s
    playful_trace/        playful, otherwise identical to held_level_trace
    playful_events/       playful + an EVENT trace: a new entry whenever
                          the movement changes, with durations, turning
                          direction and lean; the soul may sharpen it
    playful_first/        playful_events + "play comes first", no
                          withholding of known sounds, fast knocks counted

    playful_cold/         playful with a BARE start: an 8-line seed that only
                          reads the IMU, an empty experience, and an
                          embodiment text without the two logging habits

A real file in a condition folder is a visible divergence from `_shared/`
(or from the condition it links to). Which sessions were played on which
condition is listed in docs/SESSIONS.md.

Each condition is a `character.md` plus symlinks into `_shared/`. The
characters come without explanation: what *playful* or *held level* turns
into is left to the soul and to how you handle it, over the iterations.

"Handled", not "touched": the IMU feels being moved, tilted, knocked, and the
tremor of a hand; it cannot feel touch as such.

A new condition:

    cd creatures/pebble && mkdir likes_rocked && cd likes_rocked
    for f in main.py lib tune.py recipes.py embodiment.md seed_instinct.py \
             seed_experience.md creature.toml; do ln -s ../_shared/$f $f; done
    echo "You crave being handled. You like to be rocked." > character.md

A condition that must differ in seed or body gets a real file in place of
that symlink — visible divergence. Tag the commit a paper's data came from.

## Three layers of sensing, kept apart

1. **Raw + mechanisms, for the soul.** The instinct reads the raw IMU and
   gets mechanisms without judgments (`Calc.Madgwick`, `Calc.Tremor`, Ema,
   Gate, Periodicity, ...). What counts as held, gentle, level or rocked is a
   number in the seed — the soul retunes it. (The organ layer of the archived
   creatures pre-decided such things, and was partly wrong.)
2. **The frame, for the experiment** (`lib/rest.py`, runtime-owned, fixed).
   Handled vs at rest, decided with TREMOR so a hand held very still and
   level never reads as a table. It journals `EPISODE: picked up` /
   `EPISODE: #n ends — 42s handled, now at rest on Z+` / `EPISODE: a bump`
   (< 8 s), and gates swaps: a rewrite arriving while handled waits
   (`SWAP: v4 arrived while handled — it waits for rest`) and lands at the
   next rest (`SWAP: v3 -> v4 live`). One version per episode.
3. **The record, for you.** At every episode end the runtime sends
   `STAT: episode n= dur= act_mean= act_peak= tremor= jolts= level= faces=
   face_end= v=` — measured identically in every condition and version. The
   spine writes it to `logs/<session>/stats.jsonl` and keeps it OUT of the
   soul's journal. Cross-condition comparison never depends on what a soul
   chose to report.

Reporting itself is between soul and instinct; the seed sets the genre — one
`HOLD #n:` roll-up per hold, and every act as `ACT#n INTENT .. ACTION ..` /
`ACT#n OUTCOME ..`.

## When it thinks: per episode, forced by the spine — for now

`creature.toml` says `reflect = "per_episode"`: the spine summons the soul
2 s after each `EPISODE: #n ends` (the grace lets the seed's roll-up land in
the same window). The instinct's own `reflect()` is journalled but does not
summon. Remove the line and the creature decides again — reflect() becomes
the only summons, which is the system's actual premise; per-episode is a
lens for watching how a character gets implemented over iterations.

Durations are slightly inflated by the tremor measure's decay after vigorous
motion (smoke: a 40 s hold reads 41 s, a 3 s bump 5 s).

## Running

    flash creatures/pebble/playful_first --wifi <profile>   # any condition: same body
    tune  creatures/pebble/playful_first                     # bring-up
    spine creatures/pebble/playful_first                     # first session
    spine creatures/pebble/playful_first --resume            # later sessions: inherit
                                                             # experience + instinct

Each condition is one lineage: `--resume` picks up that condition's last
session from its own `logs/`.

    python creatures/pebble/_shared/smoke_pebble.py          # offline check

## Bring-up checklist (before the first real session)

1. `synthcheck` — the synth sounds (TX = G9).
2. `program 0 89` / `program 1 11` — audition the seed's pad and vibraphone
   on the SAM's ROM; change `HOLD_PROG` / `CALL_PROG` in the seed if ugly.
3. `restcheck` — on the table, in a hand held as still and level as you
   can, in a gentle hand. The frame's numbers (`lib/rest.py`) are first
   guesses (table tremor ~0.05 dps, hand ~0.5–2). The failure that matters:
   REST while in a hand (a rewrite would land mid-episode) — raise
   `TREMOR_TABLE`'s margin or `REST_HOLD_S`. Then copy what you learn into
   the seed's own hand-sense numbers too (they are separate on purpose).
4. `imulog` — note which face is screen-up (`Z+` or `Z-`) and write it into
   `embodiment.md`; `held_level` needs to know what "upside down" is.
5. One spine session with `--max-reflections 2`: check that a rewrite sent
   mid-handling waits and lands at rest.
