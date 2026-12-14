# desk — notebook

## 2026-12-11 — trace line format (proposal, for a hand edit of the instinct)

Each line gives the span it covers and the evidence; no conclusions, no
durations (the span says it), distances always in cm.

Principle: **raw facts > interpretations.** The report gives what the
sensors read; "typing", "reading", "leaning back", "a colleague" are the
soul's to infer. The segmentation is the one interpretation left in the
report — its thresholds live in the instinct, where the soul can see and
change them, and every line carries the readings it was cut on.

```
13:02–13:16 · surface active (16mg | warm 112px | beam 74cm)
13:16–13:22 · surface quiet (6mg | warm 105px | beam 81cm)
12:01–12:25 · beam far (warm 25px | beam 340cm)
12:25 left (here 11:19–12:25) | warm 18px | beam 340cm | desk 112cm (standing)
```

- No suffixes like "— then they left" on a segment: the event line that
  follows says it, with its own evidence. "left" / "arrived" are the
  instinct's own gate deciding, logged with the numbers it decided on.

- Span = when the segment began and when it ended (the gates know when a
  change began), not when the line was written.
- Segment names describe what the sensors saw: `surface active`,
  `surface quiet`, `beam far`. Not "typing" (the desk has no keyboard
  sense: it feels surface vibration, and the laptop, leaning, eating and
  a mug put down all show there) and not "leaning back".
- The keyboard counts (tools/ground_truth.py, input.csv) are ground truth
  for US — to score the soul's interpretation of the surface — not a
  sense of the desk.
- Every segment carries the median warmth and median beam distance over
  its span; events (left / arrived / desk moves) carry the values at that
  moment.
- Beam: under 200cm = something at the desk; over 200cm = the room.
  Thu/Fri: 150–200cm essentially never read (0.0–0.3%); 100–150cm was
  12% of Friday at the desk (sitting back), which the current 100cm
  threshold mislabels.

Why: on 2026-12-11 12:00–12:25 a colleague at the back of the room (~25px,
beam 340cm) kept the instinct's presence up; the trace said "leaning back
24m". In a dry reflection without hints the soul took that at face value
(sim_out/dry_reflect/). With a hint it started checking. The soul can only
doubt what the report gives it evidence to doubt — conflicting sensors are
where a model of the person (and the room) starts.

| warmth | beam | most likely |
|---|---|---|
| person-sized (>=45px) | < 200cm | them, at the desk |
| person-sized | > 200cm or no echo | them, leaning back / standing out of the beam |
| small (~20–30px) | ~300–350cm | someone else at the back of the room |
| small | no echo | desk empty |
