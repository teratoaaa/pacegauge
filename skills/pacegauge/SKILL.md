---
name: pacegauge
description: Lint a finished video for frozen shots, long stretches with no visual change, slow openings and dead air, then fix the source and re-check. Use after rendering a video (Remotion, HyperFrames, ffmpeg, any editor), or when asked whether a video feels slow, static or boring, or where it drags.
---

# pacegauge

You cannot feel that a video drags. This measures it. Everything runs locally with ffmpeg and numpy.

## Loop

1. Check the rendered file. The script is `scripts/pacegauge.py` in this skill's folder.

   ```bash
   python3 <this skill's folder>/scripts/pacegauge.py out.mp4 --json before.json --frames frames/
   ```

2. Open the still saved for each finding and find the scene in the source that produces that time range.
3. Decide whether each finding is a real fault. A held shot can be deliberate: a punchline, a chart the viewer needs time to read. Leave those alone and say so.
4. Fix the real ones in the source, not by editing the rendered file. Prefer a change that carries meaning (reveal the next point, cut to the thing being described, tighten the pause) over motion added only to pass the check.
5. Render again and compare.

   ```bash
   python3 <this skill's folder>/scripts/pacegauge.py out.mp4 --compare before.json
   ```

6. Report what changed, what you left alone and why. Stop after three rounds and ask if findings remain.

## Compare with real channels

`--reference korean-explainers` shows where the video sits against measured videos from established
channels. "Below" or "above" is context, not a fault, and does not change the exit code. This block uses an
older step-by-step measure, because the reference videos were measured that way. It misses slow wipes, so its
numbers can differ from the findings. Trust the findings. To use other
channels, measure their videos with this script, take `reference_metrics` from the `--json` report, and write a file in the format of
`references/korean-explainers.json`, then pass its path. Never compare landscape with vertical.

## Rules

| Rule | Meaning | Landscape | Vertical |
|---|---|---|---|
| `frozen` | picture stands still | 2 s | 2 s |
| `hold` | no cut or large change | 20 s | 13 s |
| `opening` | wait before the first large change | 5 s | 4 s |
| `silence` | sound drops out | 1 s | 1 s |

Change a limit with `--max-frozen`, `--max-hold`, `--max-opening` or `--max-silence` (seconds).
`--lang ko` prints findings in Korean. Exit code: 0 clean, 1 findings, 2 could not check.

## Limits

- In landscape video the bottom 25% is ignored so captions don't count as motion. Real motion there is missed too.
- About 1 in 20 scene changes is still missed, and small motion such as a line being drawn does not count as a large change. Look at the video before calling a `hold` a fault.
- Continuous background music hides pauses in speech, so `silence` finds only full drop-outs.
- It cannot see layout, so clean numbers can hide a broken picture. After adding motion, look at frames early, in the middle and late in each stretch you changed, and one while the camera moves. Check that nothing covers text or characters, that nothing is cut off in mid-air, and that the motion lasts the whole stretch.
- It measures change, not quality. A clean result does not mean the video is good.
