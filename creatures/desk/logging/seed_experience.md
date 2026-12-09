# Experience — the logging condition

## What this instinct is for
The learning desk (creatures/desk/) guesses three numbers about a person
it has never met: where "present" ends and "absent" begins in the beam
(PRESENT_MM / ABSENT_MM), and how much surface vibration is "working"
(ACT_MG). This condition runs the same body with an instinct that only
writes, for a day or a week, so those numbers can be read off a real
working pattern instead of guessed. It never moves the desk and never
asks to think — there is no reflection in this condition, and this file
is never rewritten.

## What to read the thresholds from

**Presence** — every `arrived` / `left` line carries the range at the
edge, and every minute line carries the min-max of the range and the
echo fraction. Sitting should be a tight band a few hundred mm wide;
leaning back widens it; an empty chair is either a long reading or no
echo. Put ABSENT_MM above the widest "here" reading and PRESENT_MM below
the nearest "gone" one. If they overlap, the beam is pointed wrong, not
the numbers.

**Working** — the five-bin histogram in every minute line counts 0.3 s
peaks by size: <1, 1-3, 3-10, 10-30, >30 mg. A quiet surface fills the
first bin. Typing on the bench filled the 10-30 bin with the 3-10 bin
beside it; mousing sat lower. The threshold goes in the gap between the
"hands off" minutes and the "typing" minutes; `busy%` in the same line
says what the current guess (ACT_MG 5) makes of that minute, so a wrong
guess shows as busy% disagreeing with the histogram. `working%` is the
gated version (5 s to rise, 2 min to fall) — the shape the learning seed
would actually see.

**The floor** — the quietest 50 ms in the last 4 s, in every line. It is
what this surface reads with nothing happening. If it drifts up during
the day, something is humming (a fan, the desk's own motor after a move,
a laptop charger) and the histogram's first bin will empty for reasons
that are not a person.

## Whose hand
This condition never commands a move, so every `desk A → B` line is
their hand. The seed still checks `Desk.commanded()` and writes "MY
hand?!" if it ever sees one — that would be a bug, not a behaviour.

## Caveats written in advance
- The presence and working gates use the learning seed's guesses, so
  the `arrived` / `working` edges are only as good as those; the minute
  lines are the ground truth, the edges are the guess applied to it.
- Minute lines come every 60 s while anyone is here or the surface is
  working, every 10 min otherwise, so an empty night is 50 lines, not
  500.
- `mem` dies with the power. A power cut mid-day loses that day's
  counters; the minute lines already sent are in the session log.
