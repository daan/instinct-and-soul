# Sessions

Session logs are NOT in this repository: they hold the soul's picture of
the person and their motion data. They live, gitignored, in
`creatures/<creature>/<condition>/logs/<session id>/` on the machine that
ran the spine. Each log folder keeps its own copy of the seed, the
character and the embodiment text it ran with, every instinct and
experience version, every reflection (prompt and answer), and the journal.

This file is the index: which sessions exist and what they are evidence
for. Sessions with no reflection (false starts, sensor resets) are left out.

## Pebble, one person (the author), December 2026

| Session | Condition | Model | Holds | Reflections | Versions | Note |
|---|---|---|---|---|---|---|
| 20261203_132529 | held_level | gemini-3.8-flash | 4 | 4 | 4 | first runs |
| 20261203_134836 | held_level | gemini-3.8-flash | 9 | 4 | 2 | |
| 20261203_140606 | playful_level | gemini-3.8-flash | 7 | 7 | 4 | |
| 20261203_142252 | playful | gemini-3.8-flash | 6 | 6 | 2 | |
| 20261203_143347 | playful | gemini-3.8-flash | 3 | 5 | 1 | |
| 20261203_144257 | playful | gemini-3.8-pro | 1 | 2 | 1 | |
| 20261203_144429 | playful | gemini-pro-latest | 6 | 6 | 7 | |
| 20261204_090851 | secret | gemini-pro-latest | 1 | 1 | 2 | |
| 20261204_091134 | secret | gemini-pro-latest | 6 | 6 | 7 | |
| 20261204_092752 | secret | gemini-pro-latest | 12 | 13 | 12 | 1 instinct crash |
| 20261204_134644 | secret | gemini-pro-latest | 12 | 12 | 10 | |
| 20261204_141015 | secret | gemini-pro-latest | 5 | 5 | 3 | |
| 20261204_150512 | secret | gemini-pro-latest | 20 | 17 | 14 | |
| 20261208_144949 | secret_trace | claude-opus-5-5 | 5 | 5 | 5 | first Opus run with the trace |
| 20261208_151138 | secret | gemini-pro-latest | 14 | 14 | 14 | same afternoon as the Opus runs |
| 20261208_155527 | secret_trace | claude-opus-5-5 | 9 | 9 | 10 | chains and rings of secrets; summed warmth |
| 20261209_105030 | held_level_trace | claude-opus-5-5 | 5 | 5 | 3 | words for like and dislike; first call still 45 s |
| 20261209_110452 | playful_trace | claude-opus-5-5 | 2 | 1 | 2 | stopped to change the body |
| 20261209_111655 | playful_trace | claude-opus-5-5 | 8 | 8 | 4 | face chimes, percussion, groove; body froze in hold 9 |
| 20261209_115715 | playful_events | claude-opus-5-5 | 9 | 9 | 8 | giggle, then experiments on the person; "more?" question |

## Replays (same prompts, another model)

`tools/replay.py` re-sends saved reflection prompts to another model.
Answers are in `sim_out/replay/<llm>/` (gitignored); nothing is deployed.

| Source session | Prompts | Replayed on |
|---|---|---|
| 20261208_155527, 20261208_151138 | 5 | claude-sonnet-5-5 |
| 20261209_115715 | 1-9 | gemini-pro-latest |

## Body changes that matter when comparing sessions

- 2026-12-09 about 11:10: generation number on the screen; first call moved
  from 45 s to 120 s in the trace seeds; cold-start IMU check.
- 2026-12-09 about 11:55: hardware watchdog with breadcrumb, timeouts on
  connect and send. Sessions before this could freeze silently.

## Desk

The desk sessions and ground-truth recordings are on the office machine;
see creatures/desk/README.md and creatures/desk/tools/README.md.
