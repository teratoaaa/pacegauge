#!/usr/bin/env python3
"""pacegauge - a linter for finished videos.

Finds frozen shots, stretches with no visual change, slow openings and dead air,
and reports each one with a timestamp so a coding agent (or a person) can fix it.

    python3 pacegauge.py video.mp4
    python3 pacegauge.py video.mp4 --json report.json --frames frames/
    python3 pacegauge.py fixed.mp4 --compare report.json
    python3 pacegauge.py video.mp4 --reference korean-explainers

Runs locally. Needs ffmpeg/ffprobe and numpy. No API key, no upload.
Exit code: 0 = no findings, 1 = findings, 2 = could not check the file.
"""
import argparse
import json
import os
import subprocess
import sys

try:
    import numpy as np
except ImportError:
    # Without this, Python would exit 1, which here means "findings".
    print("pacegauge: numpy is missing for this Python; try another one or install numpy", file=sys.stderr)
    sys.exit(2)

STEP = 0.15          # seconds between sampled frames
PIXEL_DELTA = 30     # a pixel "changed" if its grey value moved more than this (0-255)
STILL = 0.002        # under 0.2% of pixels changed: the picture is standing still
BIG = 0.10           # 10% or more changed at once: a cut or a large entrance
CAPTION_BAND = 0.25  # bottom part of landscape video, ignored so captions don't count as motion
AUDIO_RATE = 16000
AUDIO_BLOCK = 1600   # 0.1 s

# Defaults, in seconds. Starting points, not laws: every one has a flag.
LIMITS = {
    "landscape": {"frozen": 2.0, "hold": 20.0, "opening": 5.0, "silence": 1.0},
    "vertical": {"frozen": 2.0, "hold": 13.0, "opening": 4.0, "silence": 1.0},
}

TEXT = {
    "en": {
        "frozen": "picture is frozen for {d:.1f}s",
        "hold": "no cut or large change for {d:.1f}s",
        "opening": "first large change only comes after {d:.1f}s",
        "silence": "sound drops out for {d:.1f}s",
        "ok": "no findings",
        "found": "{n} finding(s)",
        "compare": "before -> after",
        "reference": "compared with: {name}",
        "below": "below", "within": "within", "above": "above",
    },
    "ko": {
        "frozen": "화면이 {d:.1f}초 동안 멈춰 있음",
        "hold": "{d:.1f}초 동안 장면 전환이나 큰 변화가 없음",
        "opening": "첫 큰 변화가 {d:.1f}초 뒤에야 나옴",
        "silence": "소리가 {d:.1f}초 동안 끊김",
        "ok": "발견된 문제 없음",
        "found": "문제 {n}건",
        "compare": "이전 -> 이후",
        "reference": "비교 기준: {name}",
        "below": "범위보다 낮음", "within": "범위 안", "above": "범위보다 높음",
    },
}


class CheckError(Exception):
    pass


def run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError:
        raise CheckError(f"{cmd[0]} is not installed or not on PATH")
    if p.returncode != 0:
        lines = p.stderr.decode("utf-8", "replace").strip().splitlines()
        raise CheckError(lines[-1] if lines else f"{cmd[0]} failed")
    return p.stdout


def probe(path):
    if not os.path.isfile(path):
        raise CheckError(f"no such file: {path}")
    info = json.loads(run(["ffprobe", "-v", "error", "-print_format", "json",
                           "-show_streams", "-show_format", path]))
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise CheckError("file has no video stream")
    w, h = video["width"], video["height"]
    rotation = 0
    for side in video.get("side_data_list", []):
        rotation = side.get("rotation", rotation)
    if abs(int(rotation)) % 180 == 90:
        w, h = h, w
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    return {"vertical": h > w, "has_audio": has_audio}


def picture_change(path, vertical):
    """Share of pixels that changed between consecutive samples."""
    w, h = (90, 160) if vertical else (160, 90)
    # flags=area matters: other scalers alias, and small motion reads very differently.
    raw = run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0", "-vf",
               f"fps={1 / STEP},scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"])
    frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w)
    if len(frames) < 2:
        raise CheckError("video is too short to check")
    rows = h if vertical else round(h * (1 - CAPTION_BAND))
    change = np.empty(len(frames) - 1)
    for i in range(len(change)):
        diff = np.abs(frames[i + 1, :rows].astype(np.int16) - frames[i, :rows])
        change[i] = (diff > PIXEL_DELTA).mean()
    return change


def loudness(path):
    raw = run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-ac", "1",
               "-ar", str(AUDIO_RATE), "-f", "s16le", "-"])
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    n = len(a) // AUDIO_BLOCK
    return np.sqrt((a[:n * AUDIO_BLOCK].reshape(n, AUDIO_BLOCK) ** 2).mean(axis=1))


def spans(flags, step):
    """(start, length) in seconds of every run of True."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], flags.astype(np.int8), [0]))))
    return [(s * step, (e - s) * step) for s, e in zip(edges[::2], edges[1::2])]


def check(path, limits=None, vertical=None):
    info = probe(path)
    if vertical is None:
        vertical = info["vertical"]
    layout = "vertical" if vertical else "landscape"
    lim = dict(LIMITS[layout], **(limits or {}))

    change = picture_change(path, vertical)
    duration = (len(change) + 1) * STEP
    still = spans(change < STILL, STEP)
    big = spans(change >= BIG, STEP)
    cuts = [s + STEP for s, _ in big]
    # A hold runs from the end of one large change to the start of the next, so a long
    # fast-moving passage is not counted as part of the hold that follows it.
    holds = list(zip([0.0] + [s + l for s, l in big], cuts + [duration]))

    findings = []

    def add(rule, start, length):
        findings.append({"rule": rule, "start": round(start, 1),
                         "end": round(start + length, 1), "seconds": round(length, 1)})

    for s, l in still:
        if l >= lim["frozen"]:
            add("frozen", s, l)
    for i, (a, b) in enumerate(holds):
        if i == 0 and b - a > lim["opening"]:
            add("opening", a, b - a)
        elif b - a > lim["hold"]:
            add("hold", a, b - a)

    quiet = []
    if info["has_audio"]:
        rms = loudness(path)
        if len(rms):
            # Relative to this file's own loud parts; the floor catches an all-silent track.
            floor = max(0.1 * float(np.percentile(rms, 90)), 1e-4)
            quiet = spans(rms < floor, AUDIO_BLOCK / AUDIO_RATE)
            for s, l in quiet:
                if l >= lim["silence"]:
                    add("silence", s, l)

    findings.sort(key=lambda f: (f["start"], f["rule"]))
    return {
        "file": os.path.basename(path),
        "layout": layout,
        "limits": lim,
        "metrics": {
            "duration_s": round(duration, 1),
            "big_changes_per_min": round(len(cuts) / duration * 60, 1),
            "first_big_change_s": round(cuts[0], 1) if cuts else None,
            "longest_hold_s": round(max(b - a for a, b in holds), 1),
            "frozen_pct": round(100 * sum(l for _, l in still if l >= lim["frozen"]) / duration, 1),
            "moving_pct": round(100 * float((change >= STILL).mean()), 1),
            "silent_pct": (round(100 * sum(l for _, l in quiet if l >= lim["silence"]) / duration, 1)
                           if info["has_audio"] else None),
        },
        "findings": findings,
    }


def load_reference(name):
    """A JSON file, or the name of one in the references folder next to this script's folder."""
    path = name
    if not os.path.isfile(path):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", name + ".json")
    if not os.path.isfile(path):
        raise CheckError(f"no such reference: {name}")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def against(report, reference):
    """Where each metric sits against the lowest and highest value in the reference videos."""
    rows = []
    for key, (low, high) in reference.get(report["layout"], {}).items():
        value = report["metrics"].get(key)
        if value is not None:
            rows.append({"metric": key, "value": value, "low": low, "high": high,
                         "position": "below" if value < low else "above" if value > high else "within"})
    if not rows:
        raise CheckError(f"reference has nothing for {report['layout']} video")
    return {"name": reference["name"], "metrics": rows}


def save_frames(path, findings, folder):
    """One still from the middle of each finding, so an agent can see what is on screen."""
    os.makedirs(folder, exist_ok=True)
    for i, f in enumerate(findings, 1):
        out = os.path.join(folder, f"{i:02d}_{f['rule']}_{f['start']:.1f}s.jpg")
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{(f['start'] + f['end']) / 2:.2f}",
             "-i", path, "-frames:v", "1", "-vf", "scale=640:-2", out])
        f["frame"] = out


def clock(seconds):
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def show(report, lang, before=None):
    t = TEXT[lang]
    n = len(report["findings"])
    print(f"{report['file']}  ({report['layout']}, {clock(report['metrics']['duration_s'])})")
    for f in report["findings"]:
        print(f"  {clock(f['start']):>7} - {clock(f['end']):<7} {f['rule']:<8} "
              + t[f["rule"]].format(d=f["seconds"]))
    print("  " + (t["found"].format(n=n) if n else t["ok"]))
    if "reference" in report:
        print("\n  " + t["reference"].format(name=report["reference"]["name"]))
        for r in report["reference"]["metrics"]:
            print(f"  {r['metric']:<22}{r['value']:<7} [{r['low']} - {r['high']}]  {t[r['position']]}")
    if before:
        print(f"\n  {t['compare']}")
        print(f"  {'findings':<22}{len(before['findings'])} -> {n}")
        for key, value in report["metrics"].items():
            print(f"  {key:<22}{before['metrics'].get(key)} -> {value}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Find frozen shots, long holds, slow openings and dead air.")
    p.add_argument("video")
    p.add_argument("--json", metavar="FILE", help="write the full report here")
    p.add_argument("--frames", metavar="DIR", help="save one still per finding")
    p.add_argument("--compare", metavar="FILE", help="earlier --json report to compare with")
    p.add_argument("--reference", metavar="NAME", help="compare with measured videos: a bundled name or a JSON file")
    p.add_argument("--layout", choices=["landscape", "vertical"], help="default: detected")
    p.add_argument("--lang", choices=sorted(TEXT), default="en")
    for rule in ("frozen", "hold", "opening", "silence"):
        p.add_argument(f"--max-{rule}", type=float, metavar="SEC", help=f"limit for '{rule}'")
    a = p.parse_args(argv)
    limits = {r: getattr(a, f"max_{r}") for r in ("frozen", "hold", "opening", "silence")
              if getattr(a, f"max_{r}") is not None}
    try:
        before = None
        if a.compare:
            with open(a.compare, encoding="utf-8") as fh:
                before = json.load(fh)
        report = check(a.video, limits, None if a.layout is None else a.layout == "vertical")
        if a.reference:
            report["reference"] = against(report, load_reference(a.reference))
        if a.frames:
            save_frames(a.video, report["findings"], a.frames)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2)
    except (CheckError, OSError, ValueError) as e:
        print(f"pacegauge: {e}", file=sys.stderr)
        return 2
    show(report, a.lang, before)
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
