from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scaffold" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from weekly_review import build_weekly_review, main, render_weekly_markdown, write_weekly_review  # noqa: E402


class WeeklyReviewTests(unittest.TestCase):
    def make_project(self, root: Path) -> None:
        daily = root / "out" / "daily"
        daily.mkdir(parents=True)
        candidates = {
            "date": "2026-11-30",
            "top": [
                {
                    "url": "https://kimi.com/blog/k3-1",
                    "title": "Kimi K3.1 Pro 发布",
                    "vendor": "Kimi",
                    "news_type": "模型发布",
                    "source": "Kimi",
                    "source_kind": "official",
                },
                {
                    "url": "https://openai.com/news/gpt-6",
                    "title": "OpenAI 发布 GPT-6",
                    "vendor": "OpenAI",
                    "news_type": "模型发布",
                    "source": "OpenAI",
                    "source_kind": "official",
                },
            ],
            "recommended": [],
        }
        (daily / "candidates-2026-11-30.json").write_text(json.dumps(candidates, ensure_ascii=False), encoding="utf-8")
        (daily / "candidates-2026-12-07.json").write_text(
            json.dumps({"date": "2026-12-07", "top": [{"url": "https://outside.example/news", "title": "周外候选"}], "recommended": []}, ensure_ascii=False),
            encoding="utf-8",
        )
        feedback = [
            {
                "timestamp": "2026-11-30T12:00:00Z", "date": "2026-11-30", "issue": "11.30", "bvid": "BV1test",
                "story_id": "kimi_k31", "candidate_url": "https://kimi.com/blog/k3-1", "action": "selected",
                "reason": "人工选择", "source": "kimi.com", "content_hash": "hash-kimi",
            },
            {
                "timestamp": "2026-11-30T12:01:00Z", "date": "2026-11-30", "issue": "11.30", "bvid": "BV1test",
                "story_id": "openai_gpt6", "candidate_url": "https://openai.com/news/gpt-6", "action": "selected",
                "reason": "人工选择", "source": "openai.com", "content_hash": "hash-openai",
            },
            {
                "timestamp": "2026-11-30T12:02:00Z", "date": "2026-11-30", "issue": "11.30", "bvid": "",
                "story_id": "rejected", "candidate_url": "https://media.example/rumor", "action": "rejected",
                "reason": "单一来源", "source": "media.example", "content_hash": "hash-rejected",
            },
            {
                "timestamp": "2026-11-30T12:03:00Z", "date": "2026-11-30", "issue": "11.30", "bvid": "BV1test",
                "story_id": "kimi_k31", "candidate_url": "https://kimi.com/blog/k3-1", "action": "corrected",
                "reason": "数字与原文不一致", "source": "kimi.com", "content_hash": "hash-kimi",
            },
            {
                "timestamp": "2026-11-30T12:04:00Z", "date": "2026-11-30", "issue": "11.30", "bvid": "BV1test",
                "story_id": "issue", "candidate_url": "", "action": "published",
                "reason": "上传完成", "source": "", "content_hash": "hash-issue",
            },
            {
                "timestamp": "2026-11-30T12:05:00Z", "date": "2026-11-30", "issue": "11.30", "bvid": "BV1test",
                "story_id": "cover", "candidate_url": "", "action": "cover_result",
                "reason": "不通过", "source": "人工验收", "content_hash": "hash-cover",
                "metrics": {"design": "A", "period": "2026-11-24..11-30", "impressions": 1000, "clicks": 50},
            },
        ]
        (daily / "feedback-2026-11-30.jsonl").write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in feedback) + "\n", encoding="utf-8"
        )
        publish = {
            "published_at": "2026-11-30T13:00:00Z", "bvid": "BV1test", "archive_state": 0,
            "season_ok": True, "season_verified": True, "title": "AI 早报 11.30",
        }
        (root / "out" / "publish-BV1test.json").write_text(json.dumps(publish, ensure_ascii=False), encoding="utf-8")
        (root / "out" / "publish-BVoutside.json").write_text(
            json.dumps({"published_at": "2026-12-07T13:00:00Z", "bvid": "BVoutside", "archive_state": 0}, ensure_ascii=False),
            encoding="utf-8",
        )
        config = root / "config"
        config.mkdir()
        (config / "sources.yaml").write_text("aihot:\n  enabled: true\n", encoding="utf-8")
        (root / "content.json").write_text('{"meta": {"date": "2026-11-30"}}', encoding="utf-8")

    def test_small_sample_has_only_absolute_counts_and_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_project(root)
            before = {path: path.read_bytes() for path in (root / "config" / "sources.yaml", root / "content.json")}
            report = build_weekly_review(root, "2026-W49", min_sample=10)
            self.assertEqual(report["week"], "2026-W49")
            self.assertEqual(report["sample_size"], 2)
            self.assertFalse(report["sample_sufficient"])
            self.assertEqual(report["candidate_count"], 2)
            self.assertNotIn("outside", json.dumps(report, ensure_ascii=False))
            self.assertEqual(report["selected"]["vendors"], [{"name": "Kimi", "count": 1}, {"name": "OpenAI", "count": 1}])
            self.assertEqual(report["rejected_reasons"], [{"name": "单一来源", "count": 1}])
            self.assertEqual(report["corrected_reasons"], [{"name": "数字与原文不一致", "count": 1}])
            self.assertEqual(report["cover_results"], [{"name": "不通过", "count": 1}])
            self.assertEqual(report["cover_metrics"], [{"design": "A", "count": 1, "impressions": 1000, "clicks": 50, "ctr": None}])
            self.assertEqual(report["publication_statuses"], [{"name": "已发布", "count": 1}])
            self.assertEqual(len(report["publications"]), 1)
            self.assertNotIn("ratio", json.dumps(report, ensure_ascii=False))
            markdown = render_weekly_markdown(report)
            self.assertIn("样本不足", markdown)
            self.assertNotIn("%", markdown)
            self.assertNotIn("## 排名", markdown)
            write_weekly_review(root, report)
            self.assertTrue((root / "out" / "weekly-2026-W49.json").exists())
            self.assertTrue((root / "out" / "weekly-2026-W49.md").exists())
            for path, data in before.items():
                self.assertEqual(path.read_bytes(), data)

    def test_sufficient_sample_can_include_ratios(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_project(root)
            report = build_weekly_review(root, "2026-W49", min_sample=2)
            self.assertTrue(report["sample_sufficient"])
            self.assertAlmostEqual(report["selected"]["vendors"][0]["ratio"], 0.5)
            self.assertNotIn("ratio", report["rejected_reasons"][0])
            self.assertNotIn("ratio", report["publication_statuses"][0])
            self.assertIn("%", render_weekly_markdown(report))

    def test_invalid_week_or_min_sample_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            for argv in (["--project", tmp, "--week", "2026-W54"], ["--project", tmp, "--week", "2026-W49", "--min-sample", "0"]):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    code = main(argv)
                self.assertNotEqual(code, 0)
                self.assertTrue(stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
