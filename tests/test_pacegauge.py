"""Checks pacegauge against clips whose faults are known because we build them here."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "pacegauge", "scripts"))
import pacegauge  # noqa: E402


def clip(path, parts, size="320x180", audio=None):
    """parts: [('move'|'still', seconds)]; audio: [('tone'|'quiet', seconds)] or None."""
    args, labels = [], ""
    for i, (kind, sec) in enumerate(parts):
        src = f"testsrc2=s={size}:r=20:d={sec}" if kind == "move" else f"color=c=navy:s={size}:r=20:d={sec}"
        args += ["-f", "lavfi", "-i", src]
        labels += f"[{i}:v]"
    graph = f"{labels}concat=n={len(parts)}:v=1:a=0[v]"
    maps = ["-map", "[v]"]
    if audio:
        k, labels = len(parts), ""
        for i, (kind, sec) in enumerate(audio):
            src = f"sine=f=440:r=16000:d={sec}" if kind == "tone" else f"anullsrc=r=16000:cl=mono:d={sec}"
            args += ["-f", "lavfi", "-i", src]
            labels += f"[{k + i}:a]"
        graph += f";{labels}concat=n={len(audio)}:v=0:a=1[a]"
        maps += ["-map", "[a]"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, "-filter_complex", graph, *maps,
                    "-pix_fmt", "yuv420p", "-preset", "ultrafast", path], check=True)
    return path


class PacegaugeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def only(self, report, rule):
        return [f for f in report["findings"] if f["rule"] == rule]

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            return pacegauge.main(list(args)), out.getvalue()

    def test_frozen_shot_is_found_where_it_is(self):
        r = pacegauge.check(clip(self.path("a.mp4"), [("move", 5), ("still", 6), ("move", 4)]))
        found = self.only(r, "frozen")
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["start"], 5, delta=0.4)
        self.assertAlmostEqual(found[0]["end"], 11, delta=0.4)

    def test_moving_clip_has_no_frozen_finding(self):
        r = pacegauge.check(clip(self.path("a.mp4"), [("move", 8)]))
        self.assertEqual(self.only(r, "frozen"), [])

    def test_short_pause_is_allowed(self):
        r = pacegauge.check(clip(self.path("a.mp4"), [("move", 3), ("still", 1), ("move", 3)]))
        self.assertEqual(self.only(r, "frozen"), [])

    def test_silence_is_found_where_it_is(self):
        r = pacegauge.check(clip(self.path("a.mp4"), [("move", 10)],
                                audio=[("tone", 4), ("quiet", 2), ("tone", 4)]))
        found = self.only(r, "silence")
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["start"], 4, delta=0.2)
        self.assertAlmostEqual(found[0]["seconds"], 2, delta=0.3)

    def test_fully_silent_track_is_reported(self):
        r = pacegauge.check(clip(self.path("a.mp4"), [("move", 5)], audio=[("quiet", 5)]))
        self.assertAlmostEqual(self.only(r, "silence")[0]["seconds"], 5, delta=0.3)

    def test_no_audio_track_is_not_a_fault(self):
        r = pacegauge.check(clip(self.path("a.mp4"), [("move", 4)]))
        self.assertIsNone(r["metrics"]["silent_pct"])
        self.assertEqual(self.only(r, "silence"), [])

    def test_slow_opening_and_long_hold(self):
        r = pacegauge.check(clip(self.path("a.mp4"), [("still", 7), ("move", 1), ("still", 9)]),
                           {"hold": 8})
        self.assertAlmostEqual(self.only(r, "opening")[0]["seconds"], 7, delta=0.4)
        self.assertAlmostEqual(self.only(r, "hold")[0]["seconds"], 9, delta=0.4)

    def test_vertical_is_detected(self):
        r = pacegauge.check(clip(self.path("a.mp4"), [("move", 3)], size="180x320"))
        self.assertEqual(r["layout"], "vertical")

    def test_exit_codes_and_compare(self):
        bad = clip(self.path("bad.mp4"), [("move", 3), ("still", 5), ("move", 3)])
        good = clip(self.path("good.mp4"), [("move", 3), ("still", 1), ("move", 3)])
        report = self.path("bad.json")
        code, _ = self.cli(bad, "--json", report, "--frames", self.path("frames"))
        self.assertEqual(code, 1)
        with open(report, encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertTrue(all(os.path.getsize(f["frame"]) for f in saved["findings"]))
        code, out = self.cli(good, "--compare", report)
        self.assertEqual(code, 0)
        self.assertIn("1 -> 0", out)
        self.assertEqual(self.cli(self.path("missing.mp4"))[0], 2)

    def test_reference_places_each_metric(self):
        ref = {"name": "r", "landscape": {"a": [1, 2], "b": [1, 2], "c": [1, 2], "gone": [1, 2]}}
        report = {"layout": "landscape", "metrics": {"a": 0.5, "b": 2, "c": 3, "gone": None}}
        rows = pacegauge.against(report, ref)["metrics"]
        self.assertEqual([r["position"] for r in rows], ["below", "within", "above"])

    def test_bundled_reference_and_unknown_name(self):
        video = clip(self.path("a.mp4"), [("move", 4)])
        _, out = self.cli(video, "--reference", "korean-explainers")
        self.assertIn("big_changes_per_min", out)
        self.assertEqual(self.cli(video, "--reference", "nope")[0], 2)


if __name__ == "__main__":
    unittest.main()
