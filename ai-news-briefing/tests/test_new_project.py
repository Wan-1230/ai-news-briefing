from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import new_project  # noqa: E402


class NewProjectTests(unittest.TestCase):
    def test_update_refreshes_scaffold_without_touching_user_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            (target / "assets" / "audio").mkdir(parents=True)
            (target / "assets" / "evidence").mkdir(parents=True)
            content = target / "content.json"
            audio = target / "assets" / "audio" / "vo_story.wav"
            content.write_text('{"meta": {"date": "2026-11-30"}}', encoding="utf-8")
            audio.write_bytes(b"keep-me")
            copied = new_project.copy_scaffold(target, overwrite=True)
            self.assertIn("build.py", copied)
            self.assertIn("scripts/verify_speech.py", copied)
            self.assertIn("scripts/semantic_dedupe.py", copied)
            self.assertIn("scripts/record_feedback.py", copied)
            self.assertEqual(content.read_text(encoding="utf-8"), '{"meta": {"date": "2026-11-30"}}')
            self.assertEqual(audio.read_bytes(), b"keep-me")


if __name__ == "__main__":
    unittest.main()
