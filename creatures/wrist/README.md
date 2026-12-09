# wrist — a calm creature you wear

StickS3 on the wrist + Pimoroni Haptic Buzz (DRV2605L, LRA, SDA G1 / SCL G2,
0x5A) + Polar H10 over BLE. Plan and character: `docs/PAPER2.md`.

    _shared/lib/h10.py        Polar H10: found by name, HR + RR per beat, reconnects
    _shared/lib/breath.py     stage-1 breathing from the heart's sway (RSA)
    _shared/lib/haptic.py     DRV2605L driver (ROM effects + real-time envelopes)
    _shared/lib/repertoire.py a vocabulary of sensations, named by shape
    _shared/lib/voice.py      CHIRP and BREATH, on the haptic or else the speaker
    _shared/haptic_audition.py  feel the repertoire (mpremote mount, no flashing)
    _shared/sound_audition.py   tune chirp/breath by ear (mpremote mount, no flashing)
    0_bringup/main.py         no soul, no WiFi: H10 + chirp/breath, records beats

## 0_bringup

    cd creatures/wrist/_shared
    ../../../.venv/bin/mpremote mount . run sound_audition.py      # 1. tune by ear
    # copy the knobs you like into SOUND in lib/voice.py
    flash creatures/wrist/0_bringup --no-wifi                      # 2. install

BtnA (CoreS3: tap the left half) cycles off → chirp (on your heart's tempo) → breath (at your breathing
rate; 6/min until it has an estimate, ~3 breaths). BtnB (right half): screen. Hold BtnA / touch
at boot for the REPL. Every beat is recorded to `/flash/rec/rNNN.csv`
(t_ms, rr_ms, bpm, breath_per_min, mode), one file per boot, last 10 kept.

Breath estimate on synthetic beats: within ~5 % from 6 to 20/min. Real RSA
is weaker and messier — check against a session where you count your own
breaths (and stage 2, the H10's chest accelerometer, is the real fix).

Chirp follows your heart's TEMPO, not each beat's moment: the H10 notifies
about once a second, after the beats.
