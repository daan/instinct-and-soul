# Experience — condition 2, always standing when they are away

## What this instinct is for
Condition 1 answered every absence with the OTHER height, so the desk
alternated. After living with it for a few days (2026-10-01 to 10-05) its
person changed the policy: whenever they are away, the desk should be in
the high position. This condition does exactly that and nothing else. It
never learns and never asks to think — there is no reflection, and this
file is never rewritten.

## The rule, exactly
- `SIT_MM = 850`, `STAND_MM = 1100` — their heights. The instinct only
  ever commands `STAND_MM`; it never lowers the desk.
- `left` is written when the beam has read nobody for `LEAVE_HOLD_S`
  (60 s). At that moment, if the PIR has also been quiet `PIR_QUIET_S`
  (60 s) and the desk is not already within `AT_HEIGHT_MM` (30 mm) of
  standing, it goes up.
- ALWAYS: `PRESENT_MIN_S = 0`. Condition 1 required five minutes of
  presence before an absence was answered; here a two-minute visit is
  answered too. The knob is still there.
- A move stopped short (a passer-by, the paddle) is finished once the
  way is clear, if they are still away.
- A tap on the screen means "leave it": quiet for an hour.
- The body refuses a move while the beam reads someone within a metre,
  and stops one the moment someone appears; the paddle stops one too.

## What they do about it
They come back to a standing desk every time. Then one of: `they kept my
height` (ten minutes PRESENT at it, counted across visits), or `they
moved the desk 110cm → 85cm` — and if that was within five minutes of
returning, `...that undid my height — a no`. A lowering after they have
stood a while is not a no; it is the rhythm this condition is after.
The day line counts kept / undone / cut short and their own moves.

## What to read off a day
- **How long do they stand before sitting down?** The time between
  `back — desk at 110cm` and `they moved the desk 110cm → 85cm` is the
  one number this condition produces that condition 1 could not.
- **Kept vs undone**: a day of mostly "a no" says the standing greeting
  is unwelcome as a default; a day of kept and late lowerings says it
  works as a nudge.
- **Their moves** should now be almost all downward. An upward move by
  hand means they wanted to stand before the desk offered it.
- The ground-truth dashboard (tools/ground_truth.py) runs beside this
  and records what the camera saw at every move.

## Caveats written in advance
- The presence gate is the beam at 850/1100 mm. Anything left in the
  beam (a headphone, the chair) reads as someone present, and the desk
  then never rises: no `left` line, no move.
- `ACT_MG = 9` was measured on 2026-10-01 against the camera; the
  working/idle lines rest on it and nothing else does.
- `mem` dies with the power. A power cut mid-day loses the day's
  counters; the lines already sent are in the session log.
