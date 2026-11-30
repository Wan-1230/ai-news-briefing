from __future__ import annotations

import copy
import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

SCAFFOLD = Path(__file__).resolve().parents[1] / "scaffold"
SCRIPTS = SCAFFOLD / "scripts"
sys.path.insert(0, str(SCRIPTS))

from validate_content import merge_locale, validate_locales  # noqa: E402
from tts_provider import synthesize_volcengine  # noqa: E402

SPEC = importlib.util.spec_from_file_location("brief_build_locale", SCAFFOLD / "build.py")
build = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = build
SPEC.loader.exec_module(build)


def localized_content():
    return {
        "meta": {"title": "中文标题"},
        "screens": [
            {"id": "cover", "type": "cover", "title": "中文封面", "narration": "中文开场。"},
            {
                "id": "story", "type": "story", "title": "中文标题", "subtitle": "中文副标题",
                "narration": "中文旁白。", "cards": [{"icon": "spark", "title": "卡片", "body": "内容"}],
            },
        ],
        "locales": {
            "en": {
                "meta": {"publish_title": "English title"},
                "cover": {"title": "English cover", "hook_lines": ["AI News"]},
                "screens": {
                    "cover": {"narration": "English opening."},
                    "story": {
                        "title": "English story", "subtitle": "English subtitle",
                        "narration": "English narration.",
                        "cards": [{"icon": "spark", "title": "Card", "body": "Body"}],
                    },
                },
            }
        },
    }


class LocaleTests(unittest.TestCase):
    def test_en_overlay_merges_without_mutating_source(self):
        content = localized_content()
        original = copy.deepcopy(content)
        merged = merge_locale(content, "en")
        self.assertEqual(content, original)
        self.assertEqual(merged["meta"]["publish_title"], "English title")
        self.assertEqual(merged["screens"][0]["title"], "English cover")
        self.assertEqual(merged["screens"][0]["hook_lines"], ["AI News"])
        self.assertEqual(merged["screens"][1]["title"], "English story")
        self.assertEqual(merged["screens"][1]["cards"][0]["title"], "Card")
        self.assertEqual(merged["screens"][1]["narration"], "English narration.")

    def test_missing_english_narration_fails(self):
        content = localized_content()
        del content["locales"]["en"]["screens"]["story"]["narration"]
        errors = validate_locales(content)
        self.assertTrue(any("story.narration" in error for error in errors))
        with self.assertRaisesRegex(ValueError, "英文覆盖层无效"):
            merge_locale(content, "en")

    def test_unknown_screen_id_fails(self):
        content = localized_content()
        content["locales"]["en"]["screens"]["unknown"] = {"narration": "Hello."}
        self.assertTrue(any("未知屏幕 id" in error for error in validate_locales(content)))

    def test_default_chinese_without_locales_is_unchanged(self):
        content = {"meta": {}, "screens": [{"id": "cover", "narration": "早上好。"}]}
        self.assertIs(merge_locale(content, "zh"), content)
        self.assertEqual(validate_locales(content), [])

    def test_tts_signature_changes_with_language_and_actual_text(self):
        row = {"id": "story", "narration": "English narration."}
        model = Path("model")
        base = build.tts_signature(row, "qwen-local", "Serena", 1.12, model, "en")
        self.assertNotEqual(base, build.tts_signature(row, "qwen-local", "Serena", 1.12, model, "zh"))
        changed = dict(row, narration="Changed English narration.")
        self.assertNotEqual(base, build.tts_signature(changed, "qwen-local", "Serena", 1.12, model, "en"))

    def test_volcengine_requires_explicit_matching_language(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "VOLC_TTS_LANGUAGE=en"):
                synthesize_volcengine([], Path("unused"), language="en")
        with mock.patch.dict(os.environ, {"VOLC_TTS_LANGUAGE": "zh"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "不支持当前语言"):
                synthesize_volcengine([], Path("unused"), language="en")

    def test_example_has_complete_english_overlay(self):
        content = json.loads((SCAFFOLD / "content.example.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_locales(content), [])
        merged = merge_locale(content, "en")
        self.assertEqual(len(merged["screens"]), len(content["screens"]))
        for screen in merged["screens"]:
            self.assertTrue(screen["narration"].strip())


if __name__ == "__main__":
    unittest.main()
