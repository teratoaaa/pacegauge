# pacegauge

AI agents can make a video, but they can't feel that it drags. pacegauge measures it: where the picture
freezes, where nothing changes for too long, where the opening is slow and where the sound drops out.
Then it shows how those numbers compare with channels people actually watch.

```
$ python3 skills/pacegauge/scripts/pacegauge.py short.mp4 --reference korean-explainers
short.mp4  (vertical, 2:47.4)
   0:12.8 - 0:14.8  frozen   picture is frozen for 2.1s
   1:14.8 - 1:16.9  frozen   picture is frozen for 2.1s
   ...
  compared with: Korean explainer channels (measured step by step, as they were)
  big_changes_per_min   14.0    [13.5 - 55.3]  within
  first_big_change_s    2.2     [0.1 - 6.6]  within
  longest_hold_s        15.3    [2.9 - 12.7]  above
  frozen_pct            3.9     [0.0 - 2.9]  above
```

The 15.3 s hold is an example of what the older measure gets wrong: the background changes twice in that stretch.
The findings use the newer measure, where the longest hold in this video is 6.6 s.

Runs on your machine. No API key, no upload.

## Use

Needs Python 3.9+, numpy and ffmpeg.

```bash
python3 skills/pacegauge/scripts/pacegauge.py video.mp4 --json before.json --frames frames/
python3 skills/pacegauge/scripts/pacegauge.py fixed.mp4 --compare before.json
```

As a skill, it tells the agent to look at each finding, decide whether it is a real fault, fix the source,
render again and compare. See [SKILL.md](skills/pacegauge/SKILL.md) for the rules, limits and known blind spots.

## Example: Grok Build fixing a real video

![Top: before, where the picture stands still. Bottom: after, with moving wind and rising heat.](examples/wind-chill/before-after.jpg)

A copy of one 39-second part of a narrated Korean explainer about wind chill. pacegauge found two frozen
stretches: one while the narrator says "wind at 30 km/h", one while a heated head model stands in a wind tunnel.
Grok Build (grok-4.7) added wind and heat that fit those lines, as code in the existing animation
([grok.patch](examples/wind-chill/grok.patch)). Nothing that was already there changed.

| | Before | After |
|---|---|---|
| Findings | 2 | 0 |
| Frozen | 12% | 0% |
| Moving | 51% | 64% |
| Length | 38.7 s | 38.7 s |

The numbers were already clean after Grok's first draft, but the picture was not: wind crossed the title while the
camera moved, the tunnel wind stopped in mid-air and the heat vanished within a second. It fixed these after being
told to look at frames early, in the middle and late in each stretch, and at the edges of what it had added. The
work took several runs, because a usage limit and a blocked file write interrupted it. One flaw is left: the
tunnel wind starts at the edge of the picture, not at the fan.

## Example: a small video you can render yourself

![One frame every two seconds. Top: before. Bottom: after.](examples/sky/before-after.jpg)

[examples/sky](examples/sky) renders a short explainer with one scene that sits still for 13 seconds (macOS, needs
Pillow). Grok Build (grok-4.7) was asked to find out why it drags. It used this skill, changed that one scene in
`scenes.json`, rendered again and compared:

| | Before | After |
|---|---|---|
| Length | 30.8 s | 21.4 s |
| Frozen | 42% | 0% |
| Silent | 48.8% | 22.8% |
| Findings | 6 | 4 |

It kept the four remaining one-second pauses at the ends of sentences on purpose. The new light waves cross the
title text, which pacegauge cannot see: it measures change, not layout.

## How it was checked

Large changes were compared with the scene-change times recorded by the project that rendered the videos
(illustrated Korean explainers, landscape and vertical). The settings were chosen on the first set only.

| | Scene changes found, step by step | Found now |
|---|---|---|
| 7 videos used for tuning | 176 of 194 (91%) | 186 of 194 (96%) |
| 9 other videos | 220 of 239 (92%) | 228 of 239 (95%) |

The old way compared each picture only with the one before it, so it missed wipes between pale scenes. The new
way looks 0.45 s back and ignores shifts of about one pixel, so a small shake is not counted as a change.
All of these videos share one style. Other styles have not been checked.

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests build clips with known faults and check that each one is found at the right time.

## Related

[YashwanthKumar02/cutcheck](https://github.com/YashwanthKumar02/cutcheck) checks editing defects such as
mid-word cuts, loudness and caption sync. pacegauge is about pacing, and about comparing it with other videos.

## License

MIT, except the pictures in `examples/wind-chill/before-after.jpg`. They come from the author's own video and are
shown here only as an example; all rights reserved.
