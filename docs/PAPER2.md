# paper2 — back to basics with two creatures

Branch `paper2` (from `7242a88`). Everything before it is tag
`menagerie-2026-09`; resurrect any creature with

    git checkout menagerie-2026-09 -- creatures/<name>     # or sim_creatures/<name>

Local gitignored leftovers (session logs, tune logs) of the retired creatures
were moved to `archive/` (also gitignored), not deleted.

## Creature 1 — the pebble  (`creatures/pebble/`, built)

StickS3 + Unit-Synth on a table. *You crave being handled* + a bare trait,
no explanation. One body, one seed; conditions differ only in `character.md`:
`held_level`, `playful`, `playful_level`, the `secret` game, and their
`_trace` / `_events` / `_first` variants (creatures/pebble/README.md).

Sensing in three layers: raw IMU + judgment-free mechanisms (Madgwick,
Tremor, ...) for the soul; a fixed episode frame (tremor-based rest) for the
experiment, which also gates swaps to rest; a fixed STAT: record per episode
for the experimenter, kept out of the soul's journal (`stats.jsonl`).

When it thinks: `reflect = "per_episode"` in creature.toml — the spine
summons once per episode, for now, to watch a character get implemented over
iterations. The premise (the creature decides via reflect()) returns by
deleting that line. See creatures/pebble/README.md.

## Creature 2 — the desk  (`creatures/desk/`, sensing and logging on hardware)

M5Stack CoreS3 on an IKEA Idasen sit-stand desk: ultrasound range, surface
vibration (typing), a thermal camera, and the desk itself over BLE as the
actuator. Conditions 1 and 2 and a logging creature; ground-truth tools
beside it. See creatures/desk/README.md.

## Outlook — the wrist  (not on this branch; bring-up in tag `week-2026-12-09`)

Body: StickS3 on the wrist + Pimoroni Haptic Buzz (DRV2605L, I2C 0x5A) on the
Grove port + Polar H10 chest strap over BLE.

    heartbeat   H10 standard HR profile (0x180D / 0x2A37): bpm + RR intervals
    breathing   stage 1: from RR (respiratory sinus arrhythmia);
                stage 2: H10 chest accelerometer via Polar PMD (better signal)
    wrist       StickS3 IMU
    voice       its own rhythm on the skin (DRV2605L waveforms / real-time mode)

Character (draft):

    You are a calm creature. You like it when the person you are with is calm
    too, and you notice when they are not. When the two of you have been
    still for too long you get restless and want to get moving, and you can
    only move when they do.

"You can only move when they do" is physical: it is attached to the wrist
and cannot move on its own. Its own movement IS the wrist's movement —
the embodiment says so plainly; it does not gate the haptic rhythm.

Not a metronome, not a calming device, not a haptic biofeedback display:
satisfaction is SHARED calm plus coupling, never "their HR went down" — the
restlessness after long co-stillness is the built-in guard against simply
lulling them. Every pulse change is a triplet whose outcome is about
coupling: `ACT#12 INTENT lead ACTION slow-to-6/min OUTCOME breath followed
(lag 40s)` / `... not followed`. Following vs leading is the soul's to learn.

Updates between uses: worn = BLE only, journal on the device (tilt's batch
journal); docked (VBUS > 4000 mV) = WiFi sync, reflect, deploy. This also
sidesteps WiFi+BLE coexistence on the ESP32-S3, the main hardware risk.

Ladder: `0_bringup` (haptic + H10 recorded, no soul) → `1_calm`.
Reuse: `_shared` body pattern from the pebble; BLE HR class from
`creatures/ble-example/main.py` (in the tag); batch journal from
`creatures/tilt/condition_4/main.py` (in the tag).

## Lean and clean — status

- [x] Retired creatures and `sim_creatures/` out of the tree (tag + `archive/`).
- [x] Root clutter (tune-*.log, boot-watch-*.log) moved to `archive/root-logs/`.
- [x] One body per hardware, conditions as symlinks (`creatures/pebble/_shared`).
- [ ] tuner writes its log into the creature folder, not the cwd.
- [ ] README rewrite around the two creatures.
- [ ] sim side (`sim_spine`, `creature_sim`, `mocaplib`, organs) — frozen;
      leave until a paper needs it.
