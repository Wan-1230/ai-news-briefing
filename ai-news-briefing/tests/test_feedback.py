from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scaffold" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from record_feedback import (  # noqa: E402
    append_feedback,
    content_hash,
    main,
    record_selection,
)


class FeedbackTests(unittest.TestCase):
    def record(self, out, action="selected", story_id="kimi_k31", digest="abc", **overrides):
        values = {
            "timestamp": "2026-11-30T12:00:00Z",
            "date": "2026-11-30",
            "issue": "11.30",
            "bvid": "",
            "story_id": story_id,
            "candidate_url": "https://kimi.com/blog/k3-1",
            "action": action,
            "reason": "人工选择",
            "source": "kimi.com",
            "content_hash": digest,
        }
        values.update(overrides)
        return append_feedback(out, **values)

    def test_append_writes_required_fields_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertTrue(self.record(out))
            self.assertFalse(self.record(out, timestamp="2026-11-30T13:00:00Z"))
            self.assertTrue(self.record(out, action="published", bvid="BV1test"))
            self.assertTrue(self.record(out, story_id="other", digest="abc"))
            self.assertTrue(self.record(out, digest="def"))
            path = out / "feedback-2026-11-30.jsonl"
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 4)
            self.assertEqual(
                set(rows[0]),
                {"timestamp", "date", "issue", "bvid", "story_id", "candidate_url", "action", "reason", "source", "content_hash"},
            )
            self.assertEqual(rows[0]["timestamp"], "2026-11-30T12:00:00Z")

    def test_invalid_action_or_date_fails_without_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with self.assertRaises(ValueError):
                self.record(out, action="unknown")
            with self.assertRaises(ValueError):
                self.record(out, date="2026-02-30")
            self.assertFalse((out / "feedback-2026-11-30.jsonl").exists())

    def test_cli_failure_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main([
                    "--out-dir", tmp,
                    "--date", "2026-11-30",
                    "--story-id", "story",
                    "--action", "invalid",
                    "--content-hash", "abc",
                ])
            self.assertNotEqual(code, 0)
            self.assertIn("action", stderr.getvalue())

    def test_build_selection_records_only_stories_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            content = {
                "meta": {"date": "2026-11-30", "issue": "11.30"},
                "screens": [
                    {"id": "cover", "type": "cover", "title": "封面"},
                    {
                        "id": "kimi_k31",
                        "type": "story",
                        "title": "Kimi K3.1 Pro 发布",
                        "narration": "Kimi 发布新模型。",
                        "source": "来源 · kimi.com · 原文 2026-11-30",
                        "evidence": {"source": "kimi.com", "url": "https://kimi.com/blog/k3-1"},
                    },
                    {"id": "outro", "type": "outro", "title": "结束"},
                ],
            }
            self.assertEqual(record_selection(project, content), 1)
            self.assertEqual(record_selection(project, content), 0)
            path = project / "out" / "daily" / "feedback-2026-11-30.jsonl"
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["action"], "selected")
            self.assertEqual(rows[0]["story_id"], "kimi_k31")
            expected = hashlib.sha256(
                json.dumps(content["screens"][1], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            self.assertEqual(rows[0]["content_hash"], expected)
            content["screens"][1]["narration"] = "Kimi 正式开源新模型权重。"
            self.assertEqual(record_selection(project, content), 1)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 2)

    def test_cover_metrics_are_stored_without_changing_legacy_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertTrue(self.record(
                out,
                action="cover_result",
                story_id="cover-A",
                digest="cover-a",
                metrics={"design": "A", "period": "2026-11-24..11-30", "impressions": 1000, "clicks": 50},
            ))
            self.assertTrue(self.record(
                out,
                action="cover_result",
                story_id="cover-B",
                digest="cover-b",
                metrics={"design": "B", "period": "2026-11-24..11-30", "impressions": 1000, "clicks": 80},
            ))
            self.assertTrue(self.record(out, digest="legacy"))
            rows = [json.loads(line) for line in (out / "feedback-2026-11-30.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["metrics"]["design"], "A")
            self.assertEqual(rows[1]["metrics"]["clicks"], 80)
            self.assertNotIn("metrics", rows[2])

    def test_content_hash_ignores_key_order(self):
        self.assertEqual(content_hash({"a": 1, "b": 2}), content_hash({"b": 2, "a": 1}))

    def test_corrupt_ledger_fails_without_overwriting_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = out / "feedback-2026-11-30.jsonl"
            path.write_text("{broken\n", encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main([
                    "--out-dir", str(out), "--date", "2026-11-30", "--story-id", "story",
                    "--action", "selected", "--content-hash", "abc",
                ])
            self.assertNotEqual(code, 0)
            self.assertEqual(path.read_text(encoding="utf-8"), "{broken\n")


if __name__ == "__main__":
    unittest.main()
