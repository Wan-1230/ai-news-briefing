from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

SCAFFOLD = Path(__file__).resolve().parents[1] / "scaffold"
SPEC = importlib.util.spec_from_file_location("brief_build", SCAFFOLD / "build.py")
build = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = build
SPEC.loader.exec_module(build)


class BuildAudioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        sr = build.SR
        t = np.arange(int(0.2 * sr)) / sr
        sf.write(self.root / "voice.wav", (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32), sr, subtype="PCM_16")
        build.make_click(self.root / "click.wav")
        self.args = ([self.root / "voice.wav"], [{"voiceStart": 0.1}], [{"clickAt": 0.5}], 1.0, self.root / "click.wav")

    def tearDown(self):
        self.temp.cleanup()

    def mix(self, config=None, name="mix.wav"):
        return build.build_mix(*self.args, self.root / name, audio_config=config, project=self.root)

    def test_legacy_pcm_hash_is_byte_identical(self):
        report = self.mix()
        digest = hashlib.sha256((self.root / "mix.wav").read_bytes()).hexdigest()
        self.assertEqual(digest, "f591ed74b7b2d476f735c341942500e4dac0835cc5caad9cd2bd73a140386540")
        self.assertEqual(report["clipped_samples"], 0)
        self.assertTrue((self.root / "audio-report.json").exists())
        self.assertGreaterEqual(report["click_metrics"][0]["hit_peak"], 0.10)
        self.assertLessEqual(report["click_metrics"][0]["quiet_peak"], 0.05)

    def test_bgm_loops_crops_ducks_and_keeps_duration(self):
        sr = build.SR
        t = np.arange(int(0.2 * sr)) / sr
        sf.write(self.root / "bgm.wav", (0.8 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), sr, subtype="PCM_16")
        report = self.mix({"bgm": "bgm.wav", "bgm_volume": 0.06, "duck_db": 12})
        audio, actual_sr = sf.read(self.root / "mix.wav")
        self.assertEqual(actual_sr, sr)
        self.assertEqual(len(audio), sr)
        self.assertAlmostEqual(report["duration"], 1.0)
        self.assertEqual(report["clipped_samples"], 0)
        self.assertEqual(report["duck_windows"][0]["duck_db"], 12)
        self.assertAlmostEqual(report["duck_windows"][0]["target_gain"], 10 ** (-12 / 20))
        self.assertLessEqual(report["click_metrics"][0]["quiet_peak"], 0.05)
        self.assertGreaterEqual(report["click_metrics"][0]["hit_peak"], 0.10)
        self.assertIn("bgm", [item["role"] for item in report["inputs"]])
        self.assertTrue(report["inputs"][-1]["sha256"])

    def test_transition_sfx_overlays_without_changing_timeline(self):
        sf.write(self.root / "sfx.wav", np.full(int(0.1 * build.SR), 0.5), build.SR, subtype="PCM_16")
        transitions = [{"clickAt": 0.5}]
        before = json.dumps(transitions, sort_keys=True)
        report = build.build_mix(
            self.args[0], self.args[1], transitions, self.args[3], self.args[4], self.root / "mix.wav",
            audio_config={"transition_sfx": "sfx.wav", "transition_sfx_volume": 0.25}, project=self.root,
        )
        self.assertEqual(json.dumps(transitions, sort_keys=True), before)
        self.assertAlmostEqual(report["duration"], 1.0)
        self.assertIn("transition_sfx", [item["role"] for item in report["inputs"]])
        self.assertGreaterEqual(report["click_metrics"][0]["hit_peak"], 0.10)

    def test_clipping_after_global_scaling_fails(self):
        sf.write(self.root / "bgm.wav", np.full(int(0.2 * build.SR), 0.8), build.SR, subtype="PCM_16")
        original_write = sf.write

        def write_clipped(path, data, sr, subtype):
            original_write(path, np.ones_like(data), sr, subtype=subtype)

        with mock.patch.object(build.sf, "write", side_effect=write_clipped):
            with self.assertRaisesRegex(ValueError, "削波"):
                self.mix({"bgm": "bgm.wav"})

    def test_click_threshold_is_checked_after_scaling(self):
        sf.write(self.root / "bgm.wav", np.full(int(0.2 * build.SR), 0.8), build.SR, subtype="PCM_16")
        bad_report = {"clipped_samples": 0, "click_metrics": [{"at": 0.5, "hit_peak": 0.01, "quiet_peak": 0.2}]}
        with mock.patch.object(build, "_write_audio_report", return_value=bad_report):
            with self.assertRaisesRegex(ValueError, "点击门槛失败"):
                self.mix({"bgm": "bgm.wav"})


if __name__ == "__main__":
    unittest.main()
