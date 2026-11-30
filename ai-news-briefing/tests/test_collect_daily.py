from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scaffold" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import collect_daily  # noqa: E402
from collect_daily import (  # noqa: E402
    Candidate,
    annotate_history,
    detect_type,
    detect_vendor,
    load_source_config,
    save_state,
    state_key,
)
from semantic_dedupe import (  # noqa: E402
    analyze_semantic_dedupe,
    apply_semantic_dedupe,
    build_source_overlap,
    render_dedupe_markdown,
    render_overlap_markdown,
    write_semantic_reports,
)


class CollectDailyTests(unittest.TestCase):
    def test_vendor_uses_earliest_title_entity(self):
        self.assertEqual(detect_vendor("英伟达开源机器人数据引擎，标注成本较 GPT-6Astra 降低"), "NVIDIA")
        self.assertEqual(detect_vendor("OpenAI 和 Anthropic 同时降价"), "OpenAI")

    def test_type_detection(self):
        self.assertEqual(detect_type("Reddit 开源社区封杀 AI 项目", ""), "开发生态")
        self.assertEqual(detect_type("Anthropic 向 SEC 提交 S-1", ""), "要闻")
        self.assertEqual(detect_type("MiniMax 开源 M3.1 Flash 权重", ""), "模型发布")

    def test_state_marks_new_then_continuing(self):
        candidate = Candidate(title="Kimi K3.1 Pro 发布", url="https://kimi.com/blog/k3-1", source="Kimi", source_kind="official")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            state = {"version": 1, "items": {}}
            annotate_history([candidate], state, "2026-10-28", 7)
            self.assertEqual(candidate.history_status, "new")
            save_state(path, [candidate], "2026-10-28")
            reloaded = {"version": 1, "items": {}}
            import json
            reloaded = json.loads(path.read_text(encoding="utf-8"))
            candidate.history_status = "new"
            annotate_history([candidate], reloaded, "2026-10-29", 7)
            self.assertEqual(candidate.history_status, "continuing")
            self.assertEqual(state_key(candidate), next(iter(reloaded["items"])))

    def test_source_config_can_disable_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.yaml"
            path.write_text("aihot:\n  enabled: false\n", encoding="utf-8")
            config = load_source_config(path, [])
            self.assertFalse(config["aihot"]["enabled"])
            self.assertTrue(config["ai_news_radar"]["enabled"])


class SemanticDedupeTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
        self.time = self.now.isoformat().replace("+00:00", "Z")

    def candidate(self, title, url, source="媒体甲", kind="aggregator", **kwargs):
        return Candidate(
            title=title,
            url=url,
            source=source,
            source_kind=kind,
            published_at=kwargs.pop("published_at", self.time),
            **kwargs,
        )

    def test_off_and_report_leave_candidates_unchanged(self):
        candidates = [
            self.candidate("Kimi 发布 K3.1 Pro 开放权重", "https://media.example.com/kimi-a"),
            self.candidate("Kimi K3.1 Pro 权重正式开源", "https://other.example.org/kimi-b"),
        ]
        before = [item.to_dict() for item in candidates]
        result = apply_semantic_dedupe(candidates, mode="off", threshold=0.55)
        self.assertEqual([item.to_dict() for item in result], before)
        report = analyze_semantic_dedupe(candidates, mode="report", threshold=0.55)
        self.assertEqual([item.to_dict() for item in candidates], before)
        self.assertEqual(report["mode"], "report")
        self.assertEqual(report["merged_count"], 0)
        self.assertGreaterEqual(len(report["clusters"]), 1)

    def test_report_writes_both_json_and_markdown_only_when_enabled(self):
        candidates = [
            self.candidate("Kimi 发布 K3.1 Pro 开放权重", "https://media.example.com/kimi-a", source="来源甲"),
            self.candidate("Kimi K3.1 Pro 权重正式开源", "https://other.example.org/kimi-b", source="来源乙"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            write_semantic_reports(out, "2026-11-30", candidates, mode="off")
            self.assertEqual(list(out.iterdir()), [])
            write_semantic_reports(out, "2026-11-30", candidates, mode="report", threshold=0.55)
            self.assertEqual(
                {path.name for path in out.iterdir()},
                {"dedupe-2026-11-30.json", "dedupe-2026-11-30.md", "source-overlap-2026-11-30.json", "source-overlap-2026-11-30.md"},
            )
            dedupe = json.loads((out / "dedupe-2026-11-30.json").read_text(encoding="utf-8"))
            overlap = json.loads((out / "source-overlap-2026-11-30.json").read_text(encoding="utf-8"))
            self.assertEqual(dedupe["backend"], "lexical")
            self.assertEqual(dedupe["threshold"], 0.55)
            self.assertIn("canonical", dedupe["clusters"][0])
            self.assertIn("reason", dedupe["clusters"][0])
            self.assertEqual(overlap["candidate_count"], 2)
            self.assertEqual(overlap["pairs"], [])
            self.assertIn("Jaccard", overlap["coefficient"])

    def test_merge_reuses_existing_merge_and_recomputes_counts(self):
        candidates = [
            self.candidate("Kimi 发布 K3.1 Pro 开放权重", "https://media.example.com/kimi-a"),
            self.candidate("Kimi K3.1 Pro 权重正式开源", "https://media.example.com/kimi-b"),
            self.candidate("Kimi K3.1 Pro 正式公布开放权重", "https://other.example.org/kimi-c"),
        ]
        result = apply_semantic_dedupe(candidates, mode="merge", threshold=0.55)
        self.assertEqual(len(result), 1)
        merged = result[0]
        self.assertEqual(merged.source_count, 3)
        self.assertEqual(merged.independent_source_count, 2)
        self.assertEqual(merged.to_dict()["independent_source_count"], 2)
        self.assertEqual(merged.confidence, "多源印证")
        self.assertEqual(merged.dedupe["backend"], "lexical")
        self.assertEqual(len(merged.dedupe["merged_urls"]), 3)
        self.assertEqual(merged.dedupe["canonical"], merged.url)
        self.assertIn("cluster", merged.dedupe)

    def test_same_domain_merge_keeps_old_source_count_but_not_multi_source_confidence(self):
        candidates = [
            self.candidate("Kimi 发布 K3.1 Pro 开放权重", "https://media.example.com/a"),
            self.candidate("Kimi K3.1 Pro 权重正式开源", "https://media.example.com/b"),
        ]
        result = apply_semantic_dedupe(candidates, mode="merge", threshold=0.55)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].source_count, 2)
        self.assertEqual(result[0].independent_source_count, 1)
        self.assertEqual(result[0].confidence, "单源信号")

    def test_hard_gates_reject_vendor_number_model_and_time_conflicts(self):
        pairs = [
            (
                self.candidate("Kimi 发布 K3.1 Pro", "https://a.example.com/one"),
                self.candidate("OpenAI 发布 K3.1 Pro", "https://b.example.com/two"),
                "vendor",
            ),
            (
                self.candidate("Kimi K3.1 Pro 支持 100 万 token", "https://a.example.com/one"),
                self.candidate("Kimi K3.1 Pro 支持 200 万 token", "https://b.example.com/two"),
                "number",
            ),
            (
                self.candidate("Kimi 发布 K3.1 Pro", "https://a.example.com/one"),
                self.candidate("Kimi 发布 K3.2 Pro", "https://b.example.com/two"),
                "model",
            ),
            (
                self.candidate("Kimi 发布 K3.1 Pro", "https://a.example.com/one"),
                self.candidate(
                    "Kimi 发布 K3.1 Pro",
                    "https://b.example.com/two",
                    published_at=(self.now - timedelta(days=8)).isoformat().replace("+00:00", "Z"),
                ),
                "time",
            ),
        ]
        for left, right, reason in pairs:
            with self.subTest(reason=reason):
                result = apply_semantic_dedupe([left, right], mode="merge", threshold=0.1)
                self.assertEqual(len(result), 2)
                analysis = analyze_semantic_dedupe([left, right], mode="report", threshold=0.1)
                cluster = next(c for c in analysis["clusters"] if left.url in c["urls"])
                self.assertIn(reason, cluster["reason"])

    def test_canonical_prefers_official_then_independent_sources(self):
        media = self.candidate("Kimi 发布 K3.1 Pro 开放权重", "https://media.example.com/kimi")
        same_domain = self.candidate("Kimi K3.1 Pro 权重开源", "https://media.example.com/kimi-2")
        official = self.candidate(
            "Kimi K3.1 Pro 开放权重公告",
            "https://kimi.com/blog/k3-1",
            source="Kimi",
            kind="official",
        )
        result = apply_semantic_dedupe([media, same_domain, official], mode="merge", threshold=0.5)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].url, official.url)
        self.assertEqual(result[0].source_kind, "official")
        self.assertEqual(result[0].independent_source_count, 2)
        self.assertEqual(result[0].confidence, "官方确认")

    def test_independent_count_uses_registrable_domains_not_url_count(self):
        candidate = self.candidate("Kimi K3.1 Pro 发布", "https://news.example.co.uk/a")
        candidate.merged_from = [
            {"source": "甲", "url": "https://news.example.co.uk/a", "kind": "aggregator"},
            {"source": "甲", "url": "https://www.example.co.uk/b", "kind": "aggregator"},
            {"source": "乙", "url": "https://independent.example.com/c", "kind": "daily"},
        ]
        candidate.source_count = 3
        self.assertEqual(candidate.independent_source_count, 2)
        self.assertEqual(candidate.to_dict()["source_count"], 3)

    def test_overlap_counts_and_coefficient_are_auditable(self):
        shared_a = self.candidate("Kimi 发布 K3.1 Pro", "https://a.example.com/kimi", source="来源甲")
        shared_b = self.candidate("OpenAI 发布 GPT-6", "https://b.example.com/openai", source="来源乙")
        only_a = self.candidate("Meta 开源 Llama 5", "https://a.example.com/meta", source="来源甲")
        only_b = self.candidate("DeepSeek 发布 V4", "https://b.example.com/deepseek", source="来源乙")
        shared_a.merged_from.append({"source": "来源乙", "url": shared_b.url, "kind": "aggregator"})
        shared_b.merged_from.append({"source": "来源甲", "url": shared_a.url, "kind": "aggregator"})
        report = build_source_overlap([shared_a, shared_b, only_a, only_b], "2026-11-30")
        pair = report["pairs"][0]
        self.assertEqual({pair["source_a"], pair["source_b"]}, {"来源甲", "来源乙"})
        if pair["source_a"] == "来源甲":
            self.assertEqual((pair["only_a_count"], pair["only_b_count"]), (1, 1))
        else:
            self.assertEqual((pair["only_a_count"], pair["only_b_count"]), (1, 1))
        self.assertEqual(pair["shared_count"], 2)
        self.assertEqual(pair["only_a_count"], 1)
        self.assertEqual(pair["only_b_count"], 1)
        self.assertAlmostEqual(pair["overlap_coefficient"], 0.5, places=4)
        self.assertEqual(len(pair["typical_shared_events"]), 2)
        self.assertIn("Jaccard", render_overlap_markdown(report))

    def test_complete_link_does_not_merge_transitive_conflict(self):
        candidates = [
            self.candidate("Kimi K3.1 Pro 支持 100 万 token", "https://a.example.com/a", summary="Kimi K3.1 Pro"),
            self.candidate("Kimi K3.1 Pro 正式发布", "https://b.example.com/b"),
            self.candidate("Kimi K3.1 Pro 支持 200 万 token", "https://c.example.com/c", summary="Kimi K3.1 Pro"),
        ]
        result = apply_semantic_dedupe(candidates, mode="merge", threshold=0.5)
        self.assertEqual(len(result), 2)
        self.assertFalse(any({candidates[0].url, candidates[2].url} <= set(item.dedupe["merged_urls"]) for item in result))

    def test_summary_number_conflict_blocks_merge(self):
        candidates = [
            self.candidate("Kimi K3.1 Pro 正式发布", "https://a.example.com/a", summary="上下文长度 100 万 token"),
            self.candidate("Kimi K3.1 Pro 权重开源", "https://b.example.com/b", summary="上下文长度 200 万 token"),
        ]
        result = apply_semantic_dedupe(candidates, mode="merge", threshold=0.4)
        self.assertEqual(len(result), 2)

    def test_canonical_uses_independent_count_before_score(self):
        multi = self.candidate("Kimi K3.1 Pro 正式发布", "https://a.example.com/a", kind="builder")
        multi.merged_from.append({"source": "独立媒体", "url": "https://independent.example.org/a", "kind": "daily"})
        single = self.candidate("Kimi K3.1 Pro 权重开源", "https://b.example.com/b", kind="daily")
        result = apply_semantic_dedupe([single, multi], mode="merge", threshold=0.5)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].url, multi.url)
        self.assertEqual(result[0].independent_source_count, 2)

    def test_auto_without_model_degrades_and_marks_report(self):
        candidates = [self.candidate("Kimi 发布 K3.1 Pro", "https://a.example.com/kimi")]
        with patch.dict("sys.modules", {"sentence_transformers": None}):
            report = analyze_semantic_dedupe(candidates, backend="auto", model=None)
        self.assertEqual(report["backend"], "lexical")
        self.assertTrue(report["degraded"])
        self.assertIn("未配置", report["degraded_reason"])

    def test_auto_with_unavailable_model_degrades_but_explicit_embeddings_fails(self):
        candidates = [self.candidate("Kimi 发布 K3.1 Pro", "https://a.example.com/kimi")]
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "missing-model")
            report = analyze_semantic_dedupe(candidates, backend="auto", model=missing)
            self.assertEqual(report["backend"], "lexical")
            self.assertTrue(report["degraded"])
            with self.assertRaises(ValueError):
                analyze_semantic_dedupe(candidates, backend="embeddings", model=missing)

    def test_explicit_embeddings_model_is_lazy_loaded(self):
        candidates = [
            self.candidate("Kimi 发布 K3.1 Pro", "https://a.example.com/kimi"),
            self.candidate("Kimi K3.1 Pro 权重开源", "https://b.example.com/kimi"),
        ]
        encoder = SimpleNamespace(encode=lambda texts, **kwargs: [[1.0, 0.0] for _ in texts])
        module = SimpleNamespace(SentenceTransformer=lambda model: encoder)
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict("sys.modules", {"sentence_transformers": module}):
                report = analyze_semantic_dedupe(candidates, backend="embeddings", model=tmp, threshold=0.55)
        self.assertEqual(report["backend"], "embeddings")
        self.assertFalse(report["degraded"])
        self.assertEqual(len(report["clusters"]), 1)
        self.assertIn("embeddings", render_dedupe_markdown(report))

    def test_main_off_report_and_merge_without_network(self):
        def candidates():
            return [
                self.candidate("人工智能行业今日发布开源编程工具", "https://example.com/ai", source="来源甲"),
                self.candidate("人工智能行业今日推出开源编程助手", "https://example.org/ai", source="来源乙"),
            ]

        config = {
            "ai_news_radar": {"enabled": True},
            "aihot": {"enabled": False},
            "follow_builders": {"enabled": False},
            "official_rss": {"enabled": False},
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            common = [
                "collect_daily.py", "--date", "2026-11-30", "--no-rss", "--no-state",
                "--semantic-backend", "lexical", "--out-dir", str(out),
            ]
            with patch.object(collect_daily, "load_source_config", return_value=config), patch.object(
                collect_daily, "load_ai_radar", return_value=candidates()
            ), patch.object(sys, "argv", common), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(collect_daily.main(), 0)
            self.assertFalse(list(out.glob("dedupe-*")))
            self.assertFalse(list(out.glob("source-overlap-*")))
            off = json.loads((out / "candidates-2026-11-30.json").read_text(encoding="utf-8"))
            self.assertEqual(len(off["top"]), 2)

            with patch.object(collect_daily, "load_source_config", return_value=config), patch.object(
                collect_daily, "load_ai_radar", return_value=candidates()
            ), patch.object(sys, "argv", common + ["--semantic-dedupe", "report"]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(collect_daily.main(), 0)
            report = json.loads((out / "candidates-2026-11-30.json").read_text(encoding="utf-8"))
            self.assertEqual([item["url"] for item in report["top"]], [item["url"] for item in off["top"]])
            self.assertTrue((out / "dedupe-2026-11-30.json").exists())
            self.assertTrue((out / "source-overlap-2026-11-30.md").exists())

            with patch.object(collect_daily, "load_source_config", return_value=config), patch.object(
                collect_daily, "load_ai_radar", return_value=candidates()
            ), patch.object(sys, "argv", common + ["--semantic-dedupe", "merge"]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(collect_daily.main(), 0)
            merged = json.loads((out / "candidates-2026-11-30.json").read_text(encoding="utf-8"))
            self.assertEqual(len(merged["top"]), 1)
            self.assertEqual(merged["top"][0]["independent_source_count"], 2)
            self.assertIn("dedupe", merged["top"][0])


if __name__ == "__main__":
    unittest.main()