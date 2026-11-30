from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scaffold" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import verify_speech  # noqa: E402


def content_with_story(narration="OpenAI GPT-4 scores 95 percent.", vendor="OpenAI"):
    return {
        "meta": {},
        "screens": [{
            "id": "story", "type": "story", "vendor": vendor, "narration": narration,
            "entities": [{"text": "OpenAI", "aliases": ["Open AI"]}],
        }],
    }


class AsrTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        audio = self.root / "assets" / "audio"
        audio.mkdir(parents=True)
        (audio / "vo_story.wav").write_bytes(b"injected-audio")

    def tearDown(self):
        self.temp.cleanup()

    def test_normalization_handles_case_space_hyphen_alias_and_numbers(self):
        left = verify_speech.normalize_text("OpenAI GPT-4 — ninety-five")
        right = verify_speech.normalize_text("open ai gpt 4 95")
        self.assertEqual(left, right)
        self.assertEqual(verify_speech.normalize_text("一百二十三"), "123")
        self.assertEqual(verify_speech.normalize_text("three point one"), "3.1")
        self.assertEqual(verify_speech.normalize_text("快手 Kling 4.0"), verify_speech.normalize_text("Kuaishou Kling 4.0"))

    def test_entities_include_explicit_vendor_model_and_quantities(self):
        records = verify_speech.extract_entities(content_with_story()["screens"][0])
        expected = {record["text"] for record in records}
        self.assertIn("OpenAI", expected)
        self.assertIn("GPT-4", expected)
        self.assertIn("95 percent", expected)

    def test_injected_transcript_passes_normalized_entities(self):
        report = verify_speech.verify_speech(
            self.root, "required", content=content_with_story(),
            transcriber=lambda path: {"text": "open ai gpt 4 ninety five percent", "confidence": 0.93},
        )
        self.assertEqual(report["status"], "passed")
        item = report["items"][0]
        self.assertEqual(item["confidence"], 0.93)
        self.assertIn("OpenAI", item["found"])
        self.assertIn("GPT-4", item["found"])
        self.assertEqual(item["missing"], [])
        saved = json.loads((self.root / "out" / "asr-report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["items"][0]["transcript"], "open ai gpt 4 ninety five percent")

    def test_tuple_transcriber_result_preserves_text_and_confidence(self):
        report = verify_speech.verify_speech(
            self.root, "required", content=content_with_story(),
            transcriber=lambda path: ("open ai gpt 4 95 percent", 0.88),
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["items"][0]["transcript"], "open ai gpt 4 95 percent")
        self.assertEqual(report["items"][0]["confidence"], 0.88)

    def test_missing_entities_fail_without_rewriting_content(self):
        content = content_with_story()
        before = json.dumps(content, sort_keys=True)
        report = verify_speech.verify_speech(
            self.root, "required", content=content,
            transcriber=lambda path: "nothing relevant",
        )
        self.assertEqual(report["status"], "failed")
        self.assertTrue(report["items"][0]["missing"])
        self.assertEqual(json.dumps(content, sort_keys=True), before)

    def test_auto_missing_dependency_skips_and_required_fails(self):
        with mock.patch.object(verify_speech.importlib.util, "find_spec", return_value=None):
            auto = verify_speech.verify_speech(self.root, "auto", content=content_with_story())
            required = verify_speech.verify_speech(self.root, "required", content=content_with_story())
        self.assertEqual(auto["status"], "skipped")
        self.assertIn("faster-whisper", auto["reason"])
        self.assertEqual(required["status"], "failed")

    def test_auto_missing_local_model_skips_and_required_fails(self):
        with mock.patch.object(verify_speech.importlib.util, "find_spec", return_value=object()):
            auto = verify_speech.verify_speech(
                self.root, "auto", model=str(self.root / "missing-model"), content=content_with_story()
            )
            required = verify_speech.verify_speech(
                self.root, "required", model=str(self.root / "missing-model"), content=content_with_story()
            )
        self.assertEqual(auto["status"], "skipped")
        self.assertIn("本地 ASR 模型", auto["reason"])
        self.assertEqual(required["status"], "failed")

    def test_required_without_entities_fails(self):
        content = content_with_story(narration="hello there", vendor="")
        content["screens"][0]["entities"] = []
        report = verify_speech.verify_speech(self.root, "required", content=content, transcriber=lambda path: "hello")
        self.assertEqual(report["status"], "failed")
        self.assertIn("没有可回读的关键实体", report["reason"])

    def test_default_off_does_not_load_backend(self):
        report = verify_speech.verify_speech(self.root, content=content_with_story())
        self.assertEqual(report["status"], "off")
        self.assertTrue((self.root / "out" / "asr-report.json").exists())


if __name__ == "__main__":
    unittest.main()
