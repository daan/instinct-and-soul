# Experience — condition 1, the baseline

## What this instinct is for
The learning desk (creatures/desk/) chooses when to move and learns
where. Before it is let loose, this condition runs the same body with the
simplest desk that moves at all: two fixed heights, the other one a
minute after the person leaves, once per absence. It never learns and
never asks to think — there is no reflection in this condition, and this
file is never rewritten. Two things come out of a day of it: how a
desk that always moves FEELS to its person, and a record of every move
and its outcome against which the learning desk's choices can later be
compared.

## The rule, exactly
- `SIT_MM = 850`, `STAND_MM = 1100` — their heights (2026-09-30), not the
  learning seed's 720/1100 defaults.
- They must have been here `PRESENT_MIN_S` (5 min) before a move is
  earned; a two-minute visit is not answered.
- `left` is written when the beam has read nobody for `LEAVE_HOLD_S`
  (60 s). At that moment, if the PIR has also been quiet `PIR_QUIET_S`
  (60 s), the desk goes to the other height. One move per absence.
- A tap on the screen means "leave it": quiet for an hour.
- The body refuses a move while the beam reads someone within a metre,
  and stops one the moment someone appears; the paddle stops one too.

## Whose hand, and what they did about mine
`moving the desk A → B` opens an invitation; `I raised/lowered the desk`
reports how the move ended (arrived / interrupted / ...). When they come
back, `back — desk at B (I put it there; was A)`. Then one of:
`they kept my height` (10 min of working at it), or `they moved the desk
B → A ... that undid my height — a no` (within 5 min of returning). The
day line counts kept / undone / cut short. Nothing changes because of a
no; this condition does not adapt.

## What to read off a day
- **Does the minute feel right?** Count the moves the day line reports
  against the number of times they actually left. A printer run that
  moved the desk is a move too many; a lunch that did not is one too
  few. `LEAVE_HOLD_S` and `PRESENT_MIN_S` are the two knobs.
- **Kept vs undone** is the first measure of whether the invitation is
  ever welcome at all — before any learning of heights or moments.
- **PIR vs the beam**: every minute line carries both. Where the beam
  says present and the PIR has been quiet for minutes, they sit still;
  where the PIR fires and the beam reads nobody, someone walked by.
- The ground-truth dashboard (tools/ground_truth.py) runs beside this
  and records what the camera saw at every move.

## Caveats written in advance
- The presence gate is the learning seed's guess (850/1100 mm), and the
  range unit's aim has been changing: a beam that reads the desk itself
  reads "present" forever and this desk never moves.
- Commanded moves through the real-desk adapter were first tried on
  2026-10-01, from the tuner; this seed is their first unattended use.
- `mem` dies with the power. A power cut mid-day loses the day's
  counters; the lines already sent are in the session log.
