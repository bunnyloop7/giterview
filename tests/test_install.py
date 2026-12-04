"""Unit tests for scripts/install.py (5-agent cross-platform installer)."""

from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import install  # noqa: E402


class TestInstallScript(unittest.TestCase):
    def test_all_five_agents_link_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = pathlib.Path(tmp)
            rc = install.main(["--all", "--home", str(fake_home)])
            self.assertEqual(rc, 0)

            targets = install.default_agent_targets(fake_home)
            for agent in ("antigravity", "claude", "codex", "opencode", "grok"):
                dest = targets[agent]
                self.assertTrue((dest / "SKILL.md").is_file(), f"Missing SKILL.md for {agent}")
                self.assertTrue(
                    (dest / "scripts" / "analyze_repo.py").is_file(),
                    f"Missing analyze_repo.py for {agent}",
                )

            # Re-running without --force should be idempotent (unchanged)
            rc2 = install.main(["--all", "--home", str(fake_home)])
            self.assertEqual(rc2, 0)

            # Uninstall all 5 cleanly
            rc3 = install.main(["--all", "--uninstall", "--home", str(fake_home)])
            self.assertEqual(rc3, 0)
            for agent in ("antigravity", "claude", "codex", "opencode", "grok"):
                self.assertFalse(targets[agent].exists(), f"Still exists after uninstall: {agent}")

    def test_copy_mode_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = pathlib.Path(tmp)
            rc_dry = install.main(["--agents", "grok,opencode", "--dry-run", "--home", str(fake_home)])
            self.assertEqual(rc_dry, 0)
            targets = install.default_agent_targets(fake_home)
            self.assertFalse(targets["grok"].exists())

            rc_copy = install.main(["--agents", "grok,agents", "--copy", "--home", str(fake_home)])
            self.assertEqual(rc_copy, 0)
            self.assertTrue((targets["grok"] / "SKILL.md").is_file())
            self.assertTrue((targets["agents"] / "SKILL.md").is_file())

    def test_invalid_agent_returns_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc = install.main(["--agents", "unknown_agent", "--home", tmp])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
