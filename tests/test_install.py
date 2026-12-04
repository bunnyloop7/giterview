"""Unit tests for scripts/install.py (5-agent cross-platform installer)."""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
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

    def test_broken_link_or_junction_replaced_with_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            fake_home = tmp_path / "home"
            ephemeral_src = tmp_path / "ephemeral_src"
            ephemeral_src.mkdir()
            (ephemeral_src / "SKILL.md").write_text("---\nname: giterview\n---\n", encoding="utf-8")

            dest = install.default_agent_targets(fake_home)["grok"]
            install.install_to_target(ephemeral_src, dest)
            # Delete target so link/junction becomes broken
            shutil.rmtree(ephemeral_src)

            self.assertTrue(install._path_present(dest))
            msg = install.install_to_target(install.repo_skill_source(), dest, force=True)
            self.assertIn("linked", msg)
            self.assertTrue((dest / "SKILL.md").is_file())

    def test_link_paths_with_shell_metacharacters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp) / "R&D %TEMP% ^x"
            src = base / "skill src"
            src.mkdir(parents=True)
            (src / "SKILL.md").write_text("---\nname: giterview\n---\n", encoding="utf-8")
            dest = base / "home & co" / ".claude" / "skills" / "giterview"

            msg = install.install_to_target(src, dest)
            self.assertIn("linked", msg)
            self.assertTrue((dest / "SKILL.md").is_file())
            self.assertTrue(install._is_link_or_junction(dest))

            install.uninstall_from_target(dest)
            self.assertFalse(install._path_present(dest))
            self.assertTrue((src / "SKILL.md").is_file(), "uninstall must not touch the link target")

    def test_invalid_agent_returns_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc = install.main(["--agents", "unknown_agent", "--home", tmp])
            self.assertEqual(rc, 2)

    def test_node_cli_install_and_uninstall(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        cli = str(REPO_ROOT / "bin" / "giterview.mjs")
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = pathlib.Path(tmp)
            res = subprocess.run(
                [node, cli, "install", "--all", "--home", str(fake_home)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            self.assertIn("[grok] copied:", res.stdout)
            targets = install.default_agent_targets(fake_home)
            for agent in ("antigravity", "claude", "codex", "opencode", "grok"):
                self.assertTrue((targets[agent] / "SKILL.md").is_file())

            res_rm = subprocess.run(
                [node, cli, "install", "--all", "--uninstall", "--home", str(fake_home)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            self.assertIn("[grok] removed:", res_rm.stdout)
            for agent in ("antigravity", "claude", "codex", "opencode", "grok"):
                self.assertFalse(targets[agent].exists())


if __name__ == "__main__":
    unittest.main()
