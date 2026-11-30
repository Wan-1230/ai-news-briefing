from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCAFFOLD = Path(__file__).resolve().parents[1] / "scaffold"
sys.path.insert(0, str(SCAFFOLD))

import build  # noqa: E402


class CompositionTests(unittest.TestCase):
    def documents(self):
        template = (SCAFFOLD / "template.tpl").read_text(encoding="utf-8")
        return build.build_modular_documents(
            template,
            '<nav id="nav">NAV</nav>',
            '<section class="screen" id="screen-cover">SCREENS</section>',
            '<div id="dock">DOCK</div>',
            '{"total": 12.5, "screens": [], "transitions": []}',
            12.5,
        )

    def test_root_hosts_stage_and_audio(self):
        root, _stage, _assets = self.documents()
        self.assertIn('data-composition-id="main"', root)
        self.assertIn('data-composition-src="compositions/stage.html"', root)
        self.assertIn('id="stage-clip"', root)
        self.assertIn('id="mix"', root)
        self.assertIn('window.__timelines["main"]', root)
        self.assertNotIn("{{", root)

    def test_stage_is_template_with_external_assets(self):
        _root, stage, assets = self.documents()
        self.assertTrue(stage.startswith("<template"))
        self.assertIn('data-composition-id="stage"', stage)
        self.assertIn('src="stage.js"', stage)
        self.assertIn("NAV", stage)
        self.assertIn("SCREENS", stage)
        self.assertIn("DOCK", stage)
        self.assertNotIn("{{", stage)
        self.assertIn("window.__timelines[\"stage\"]", assets["stage.js"])
        self.assertIn('url("../assets/fonts/', stage)
        self.assertLess(len(stage.splitlines()), 300)

    def test_modular_stage_does_not_duplicate_root_ids(self):
        _root, stage, _assets = self.documents()
        self.assertNotIn('id="root"', stage)
        self.assertNotIn('id="mix"', stage)
        self.assertNotIn('id="stage-clip"', stage)


if __name__ == "__main__":
    unittest.main()
