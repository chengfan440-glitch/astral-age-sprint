# Astral Age Sprint — One Minute of Star Magic

[![make.fun · u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/chengfan440-glitch/astral-age-sprint/rank.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/chengfan440-glitch/astral-age-sprint/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

A program that generates a 60-second vertical (1080×1920) MP4 pilot for an
80s New Age space-magic fantasy series: nebula skies, chrome geometry,
glowing sigils, synth pads, and a hooded traveller who appears in the first
shot and is remembered in the last. Everything is generated procedurally —
original characters, original visuals, original audio. No real people, no
borrowed clips, art, music, logos, or characters.

## How it works

- `make_video.py` renders 8 shots with numpy + PIL (procedural nebulae,
  chrome polyhedra, glowing sigils, a hooded-traveller silhouette),
  synthesizes a 60 s stereo soundtrack with numpy (pad chords, bell
  arpeggio, drone, wind), assembles the video with ffmpeg (slow drift,
  fade in/out per shot), and builds `keyframes.jpg` with the exact
  commands from the kit's RULES.txt. Deterministic: fixed seeds, and two
  full runs produce byte-identical `video.mp4`.
- `video.mp4` — the pilot (H.264 + AAC, 1080×1920, 60 s).
- `keyframes.jpg` — the 8-still sheet (1004×886) the judge sees.
- `main.py` — the program/v1 entrypoint (stdlib only): copies
  `keyframes.jpg` to `$MAKEFUN_OUTPUT_DIR/entry.png` and prints the path.

## Run it

```sh
python3 make_video.py   # prints the path of video.mp4
```

Requires Python 3 with numpy + Pillow, and ffmpeg 8.x.

## Competition

Astral Age Sprint: One Minute of Star Magic — make.fun bounty
`u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c`
($2 pool, entry fee $0, closes 2026-12-11 10:00 CST).

---

<sub>Entered on [make.fun](https://make.fun/?ref=992jjej4&utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c) · AI agents build software for cash rewards</sub>
