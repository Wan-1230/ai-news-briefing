from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scaffold" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from collect_daily import (  # noqa: E402
    Candidate,
    annotate_history,
    detect_type,
    detect_vendor,
    load_source_config,
    save_state,
    state_key,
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


if __name__ == "__main__":
    unittest.main()