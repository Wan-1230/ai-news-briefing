from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "scaffold" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import make_covers  # noqa: E402


CONTENT = {
    "meta": {"date": "2026-11-30", "issue": "11.30"},
    "nav": [{"name": "要闻", "w": 1}],
    "screens": [
        {
            "id": "cover",
            "type": "cover",
            "title": "AI 资本战开打",
            "headline": "AI 资本战开打",
            "hook_lines": ["AI 资本", "战开打"],
            "subhook": "Anthropic 冲 IPO",
            "logos": ["openai", "anthropic"],
        },
        {"id": "story", "type": "story", "vendor": "OpenAI", "title": "OpenAI 发布新模型"},
    ],
}


class FakePage:
    def goto(self, _url):
        return None

    def evaluate(self, _script):
        return True

    def wait_for_timeout(self, _milliseconds):
        return None

    def screenshot(self, path):
        Image.new("RGB", (96, 54), "#141210").save(path)

    def close(self):
        return None


class FakeBrowser:
    def new_page(self, **_kwargs):
        return FakePage()

    def close(self):
        return None


class FakeChromium:
    def launch(self, **_kwargs):
        return FakeBrowser()


class FakePlaywright:
    chromium = FakeChromium()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class CoverTests(unittest.TestCase):
    def project(self, root: Path) -> Path:
        (root / "content.json").write_text(json.dumps(CONTENT, ensure_ascii=False), encoding="utf-8")
        return root

    def test_a_is_default_and_b_has_distinct_layout(self):
        html_a = make_covers.build_html(CONTENT, "16x9", Path("."), "zh", "A")
        html_b = make_covers.build_html(CONTENT, "16x9", Path("."), "zh", "B")
        self.assertIn('<div class="cover landscape">', html_a)
        self.assertIn('<div class="cover landscape design-b">', html_b)
        self.assertIn("text-align: center", html_b)
        self.assertNotEqual(html_a, html_b)

    def test_invalid_design_fails(self):
        with self.assertRaises(ValueError):
            make_covers.build_html(CONTENT, "16x9", Path("."), "zh", "C")

    def test_default_generates_selected_alias_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(make_covers, "sync_playwright", lambda: FakePlaywright()):
            root = self.project(Path(tmp))
            outputs = make_covers.generate_covers(root)
            self.assertEqual(len(outputs), 8)
            covers = root / "out" / "covers"
            manifest = json.loads((covers / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["design"], "A")
            self.assertEqual(len(manifest["covers"]), 4)
            self.assertEqual(len(manifest["variants"]), 4)
            for alias in manifest["covers"]:
                self.assertTrue((root / alias).exists())
            candidate = covers / "cover_A_16x9.png"
            alias = covers / "cover_16x9.png"
            self.assertEqual(
                hashlib.sha256(candidate.read_bytes()).hexdigest(),
                hashlib.sha256(alias.read_bytes()).hexdigest(),
            )
            experiment = json.loads((covers / "cover-experiment.json").read_text(encoding="utf-8"))
            self.assertEqual(experiment["selected"], "A")
            self.assertIsNone(experiment["metrics"])

    def test_all_variants_and_explicit_b_selection(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(make_covers, "sync_playwright", lambda: FakePlaywright()):
            root = self.project(Path(tmp))
            make_covers.generate_covers(root, all_variants=True)
            covers = root / "out" / "covers"
            manifest = json.loads((covers / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["variants"]), 8)
            self.assertEqual({item["design"] for item in manifest["variants"]}, {"A", "B"})
            make_covers.generate_covers(root, design="B")
            manifest = json.loads((covers / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["selected"], "B")
            self.assertEqual(
                hashlib.sha256((covers / "cover_B_4x3.jpg").read_bytes()).hexdigest(),
                hashlib.sha256((covers / "cover_4x3.jpg").read_bytes()).hexdigest(),
            )


if __name__ == "__main__":
    unittest.main()
