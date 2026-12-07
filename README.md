# Astral Age Sprint: One Minute of Star Magic

[![make.fun](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/dankurniaone/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/rank.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/dankurniaone/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

[Bounty page](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

A 60-second vertical pilot for an 80s New Age space magic fantasy series.
Lyra, a hooded traveller in a violet cloak with a chrome crescent circlet,
steps through a chrome portal, crosses a crystal desert under twin moons,
climbs a floating chrome temple, casts a golden sigil, sails a nebula sea,
finds a glowing orb in a crystal garden, and comes home as the sky ignites.

Everything in it is original and made by this repository's own program:
every pixel is drawn procedurally by `make_video.py` (nebula skies, chrome
geometry, glowing sigils, the traveller herself) and every note of the
synth-pad soundtrack is synthesised by the same program. No borrowed
footage, art, music, logos or characters.

## Files

- `video.mp4` — the video: 60 s, 1080x1920, H.264 + AAC
- `keyframes.jpg` — the sheet of 8 stills the judge sees, made from
  `video.mp4` with the exact ffmpeg commands from the competition rules
- `make_video.py` — the program that made the video and the sheet
  (run it with `python3 make_video.py`; needs ffmpeg, ffprobe, PIL, numpy)
- `main.py` — the entrypoint: copies `keyframes.jpg` to
  `$MAKEFUN_OUTPUT_DIR/entry.png` and prints that path
