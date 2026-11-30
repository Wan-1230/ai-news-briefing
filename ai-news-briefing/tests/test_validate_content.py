from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "scaffold" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from validate_content import validate_content  # noqa: E402


def make_project(root: Path, approved: bool = True) -> dict:
    evidence_dir = root / "assets" / "evidence"
    evidence_dir.mkdir(parents=True)
    image_path = evidence_dir / "story.png"
    Image.effect_noise((1000, 600), 100).convert("RGB").save(image_path)
    rel = "assets/evidence/story.png"
    manifest = [{
        "image": rel,
        "status": "ok",
        "quality": "ok",
        "approved": approved,
        "final_url": "https://example.com/news",
        "captured_at": "2026-10-28T00:00:00Z",
        "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
    }]
    (evidence_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return {
        "meta": {"date": "2026-10-28", "issue": "10.28", "voice_provider": "qwen-local"},
        "nav": [{"name": "要闻", "w": 10}],
        "screens": [
            {
                "id": "cover", "type": "cover", "nav": "要闻", "category": "要闻",
                "categoryColor": "#C8552C", "vendorColor": "#000000", "vendor": "Anthropic",
                "title": "测试早报", "headline": "AI 资本战开打", "hook_lines": ["AI 资本", "战开打"],
                "subhook": "Anthropic 发布新模型", "subtitle": "1 条要闻", "caption": "欢迎收听",
                "narration": "早上好，欢迎收听今天的 AI 早报。", "index": [{"cat": "要闻", "text": "测试新闻"}],
            },
            {
                "id": "story", "type": "story", "nav": "要闻", "category": "要闻",
                "categoryColor": "#C8552C", "vendorColor": "#000000", "vendor": "Anthropic",
                "title": "测试新闻", "subtitle": "官方发布", "source": "来源 · example.com · 原文 2026-10-28",
                "caption": "测试新闻", "narration": "Anthropic 发布测试模型。",
                "cards": [{"icon": "spark", "title": "发布", "body": "Anthropic 发布测试模型。"}],
                "evidence": {"image": rel, "label": "官方公告", "source": "example.com", "captured": "截取 2026-10-28"},
            },
            {
                "id": "outro", "type": "outro", "nav": "要闻", "category": "要闻",
                "categoryColor": "#C8552C", "vendorColor": "#000000", "vendor": "橘鸦",
                "title": "明天见", "subtitle": "1 条要闻", "caption": "以上就是今天的 AI 早报",
                "narration": "明天见。", "recap": [{"name": "Anthropic", "color": "#000000"}],
            },
        ],
    }


class ValidateContentTests(unittest.TestCase):
    def test_valid_content_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root)
            errors, warnings, stats = validate_content(content, root)
            self.assertEqual(errors, [])
            self.assertEqual(stats["stories"], 1)

    def test_missing_evidence_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root)
            (root / "assets" / "evidence" / "story.png").unlink()
            errors, _, _ = validate_content(content, root)
            self.assertTrue(any("截图不存在" in error for error in errors))

    def test_index_count_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root)
            content["screens"][0]["index"] = []
            errors, _, _ = validate_content(content, root)
            self.assertTrue(any("cover.index" in error for error in errors))

    def test_strict_evidence_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root, approved=False)
            errors, _, _ = validate_content(content, root, strict_evidence=True)
            self.assertTrue(any("approved=true" in error for error in errors))

    def test_hash_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root)
            (root / "assets" / "evidence" / "story.png").write_bytes(b"tampered")
            errors, _, _ = validate_content(content, root)
            self.assertTrue(any("sha256" in error for error in errors))
    def test_audio_config_defaults_and_ranges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root)
            content["meta"]["audio"] = {
                "bgm": "assets/audio/bgm.wav",
                "bgm_volume": 0.06,
                "transition_sfx_volume": 0.25,
                "duck_db": 12,
            }
            errors, _, _ = validate_content(content, root)
            self.assertEqual(errors, [])

    def test_invalid_audio_fields_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root)
            content["meta"]["audio"] = {
                "bgm": "../private.wav",
                "bgm_volume": 1.1,
                "transition_sfx_volume": -0.1,
                "duck_db": 61,
            }
            errors, _, _ = validate_content(content, root)
            self.assertTrue(any("不能越出工程目录" in error for error in errors))
            self.assertTrue(any("bgm_volume" in error for error in errors))
            self.assertTrue(any("transition_sfx_volume" in error for error in errors))
            self.assertTrue(any("duck_db" in error for error in errors))

    def test_missing_english_narration_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root)
            content["locales"] = {"en": {"screens": {"story": {"narration": "English story."}}}}
            errors, _, _ = validate_content(content, root)
            self.assertTrue(any("cover.narration" in error for error in errors))
            self.assertTrue(any("outro.narration" in error for error in errors))

    def test_invalid_locales_structure_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = make_project(root)
            content["locales"] = {"en": {"screens": []}}
            errors, _, _ = validate_content(content, root)
            self.assertTrue(any("locales.en.screens" in error for error in errors))


if __name__ == "__main__":
    unittest.main()