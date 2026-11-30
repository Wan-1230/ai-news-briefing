from __future__ import annotations

import ast
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scaffold" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import export_delivery  # noqa: E402
from export_delivery import build_srt, srt_time, wrap_text  # noqa: E402
from publish_bilibili import build_tags, build_title, parse_aid, parse_bvid, parse_json_output  # noqa: E402
from validate_content import LOGO_KEYS  # noqa: E402


class DeliveryTests(unittest.TestCase):
    def test_srt_timestamp(self):
        self.assertEqual(srt_time(3661.234), "01:01:01,234")

    def test_srt_uses_timeline(self):
        content = {"screens": [{"id": "cover", "narration": "早上好。"}]}
        timeline = {"screens": [{"id": "cover", "voiceStart": 0.85, "dur": 2.0}]}
        srt = build_srt(content, timeline)
        self.assertIn("00:00:00,850 --> 00:00:02,850", srt)
        self.assertIn("早上好。", srt)

    def test_wrap_text(self):
        self.assertIn("\n", wrap_text("这是一句很长的中文旁白，用来验证换行不会丢字。", width=10))

    def test_publish_parsers(self):
        output = 'ResponseData { code: 0, data: Some(Object {"aid": Number(123), "bvid": String("BV1AYx366ESi")}) }'
        self.assertEqual(parse_bvid(output), "BV1AYx366ESi")
        self.assertEqual(parse_aid(output), "123")
        self.assertEqual(parse_json_output('INFO\n{"archive":{"state":0}}')["archive"]["state"], 0)

    def test_logo_registry_matches_validator(self):
        source = (SCRIPTS / "make_covers.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        logo_map = None
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "LOGO_MAP" for t in node.targets):
                logo_map = ast.literal_eval(node.value)
                break
        self.assertIsNotNone(logo_map)
        self.assertEqual(set(logo_map), LOGO_KEYS)
        for filename, _ in logo_map.values():
            self.assertTrue((SCRIPTS.parent / "assets" / "logos" / filename).exists(), filename)

    def test_publish_metadata(self):
        content = {
            "meta": {"issue": "10.28"},
            "screens": [
                {"type": "cover", "title": "AI 资本战开打"},
                {"type": "story", "vendor": "Kimi"},
                {"type": "story", "vendor": "OpenAI"},
            ],
        }
        self.assertIn("AI 早报", build_title(content))
        self.assertIn("Kimi", build_tags(content))
        self.assertLessEqual(len(build_tags(content).split(",")), 10)
    def test_english_delivery_files_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = {
                "meta": {"issue": "11.30"},
                "screens": [
                    {"id": "cover", "type": "cover", "title": "中文封面", "narration": "中文开场。"},
                    {
                        "id": "story", "type": "story", "title": "中文故事", "narration": "中文旁白。",
                        "evidence": {"source": "example.com", "url": "https://example.com/original"},
                    },
                ],
                "locales": {
                    "en": {
                        "meta": {"publish_title": "English briefing", "publish_description": "English description."},
                        "cover": {"title": "English cover"},
                        "screens": {
                            "cover": {"narration": "English opening."},
                            "story": {"title": "English story", "narration": "English narration."},
                        },
                    }
                },
            }
            (root / "content.json").write_text(json.dumps(content), encoding="utf-8")
            audio = root / "assets" / "audio"
            audio.mkdir(parents=True)
            (audio / "timeline.json").write_text(json.dumps({"screens": [
                {"id": "cover", "voiceStart": 0.85, "dur": 1.0},
                {"id": "story", "voiceStart": 2.0, "dur": 1.5},
            ]}), encoding="utf-8")
            video = root / "out" / "video.mp4"
            video.parent.mkdir()
            video.write_bytes(b"video")
            covers = root / "out" / "covers"
            covers.mkdir()
            (covers / "cover_16x9.en.jpg").write_bytes(b"cover16")
            (covers / "cover_4x3.en.jpg").write_bytes(b"cover4")
            argv = [
                "export_delivery.py", "--project", str(root), "--locale", "en", "--video", str(video),
            ]
            with mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
                self.assertEqual(export_delivery.main(), 0)
            delivery = root / "delivery"
            for name in ("subtitles.en.srt", "description.en.md", "publish.en.json", "sources.en.md", "manifest.en.json"):
                self.assertTrue((delivery / name).exists(), name)
            self.assertIn("English narration.", (delivery / "subtitles.en.srt").read_text(encoding="utf-8"))
            self.assertIn("English briefing", (delivery / "description.en.md").read_text(encoding="utf-8"))
            publish = json.loads((delivery / "publish.en.json").read_text(encoding="utf-8"))
            self.assertEqual(publish["locale"], "en")
            self.assertIn("AI Briefing", publish["title"])
            self.assertNotIn("AI 早报", publish["title"])
            self.assertEqual(publish["desc"], "English description.")
            self.assertIn("https://example.com/original", (delivery / "sources.en.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()