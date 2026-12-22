"""Tests for the deliver skill's lane_settings.py. Run: python -m unittest discover -s skills/implement/scripts/tests"""
import importlib.util, json, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "deliver" / "scripts" / "lane_settings.py"
spec = importlib.util.spec_from_file_location("lane_settings", SCRIPT)
ls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ls)


class LaneSettings(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        t = Path(td.name)
        self.config, self.repo = t / "config", t / "repo"
        (self.config / "skills").mkdir(parents=True)
        for s in ("implement", "screenshots", "ui-design", "graphify", "cloudflare"):
            (self.config / "skills" / s).mkdir()
            (self.config / "skills" / s / "SKILL.md").write_text("x")
        (self.config / "skills" / "synced").mkdir()  # not a skill: no SKILL.md
        (self.config / "settings.json").write_text(json.dumps({"enabledPlugins": {
            "runpod@runpod": True, "ai-sdlc@market": True, "old@x": False}}))
        synced = self.config / "plugins" / "synced" / "acct"
        for d in ("figma", "engineering~g2"):
            (synced / d / ".claude-plugin").mkdir(parents=True)
        (synced / "figma" / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "figma"}))
        (self.repo / ".claude").mkdir(parents=True)

    def plan(self, **kw):
        args = dict(keep_plugins=[], keep_skills=[], connectors="auto", deny=list(ls.DEFAULT_DENY))
        args.update(kw)
        return ls.plan(self.config, self.repo, **args)

    def test_turns_off_what_lanes_do_not_use_and_keeps_ai_sdlc(self):
        p = self.plan()
        self.assertEqual(p["enabledPlugins"], {"engineering@synced": False, "figma@synced": False, "runpod@runpod": False})
        self.assertEqual(p["skillOverrides"], {"cloudflare": "off", "graphify": "off", "ui-design": "off"})
        self.assertTrue(p["disableClaudeAiConnectors"])
        self.assertIn("mcp__claude-artifacts", p["permissions"]["deny"])

    def test_keeps_figma_and_artifacts_when_the_designs_need_them(self):
        (self.repo / ".claude" / "screenshots.config.json").write_text(json.dumps({"designs": "docs/designs.md"}))
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "designs.md").write_text(
            "Frames: https://www.figma.com/design/abc\nCanvas: https://claude.ai/artifact/xyz\n")
        p = self.plan()
        self.assertNotIn("figma@synced", p["enabledPlugins"])
        self.assertNotIn("disableClaudeAiConnectors", p)
        self.assertNotIn("mcp__claude-artifacts", p["permissions"]["deny"])

    def test_keep_lists_and_merge_only_add(self):
        p = self.plan(keep_plugins=["runpod@runpod"], keep_skills=["graphify"], connectors="on")
        self.assertNotIn("runpod@runpod", p["enabledPlugins"])
        self.assertNotIn("graphify", p["skillOverrides"])
        existing = {"permissions": {"allow": ["Bash(npm *)"], "deny": ["mcp__scheduled-tasks"]},
                    "enabledPlugins": {"figma@synced": True}, "disableClaudeAiConnectors": False}
        m = ls.merge(existing, self.plan())
        self.assertEqual(m["permissions"]["allow"], ["Bash(npm *)"])
        self.assertEqual(m["permissions"]["deny"].count("mcp__scheduled-tasks"), 1)
        self.assertTrue(m["enabledPlugins"]["figma@synced"])   # the file's own entry wins
        self.assertFalse(m["disableClaudeAiConnectors"])


if __name__ == "__main__":
    unittest.main()
