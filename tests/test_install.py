"""Unit tests for scripts/install.py (5-agent cross-platform installer)."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import install  # noqa: E402

NODE = shutil.which("node")
NODE_CLI = str(REPO_ROOT / "bin" / "giterview.mjs")


def _make_skill(base: pathlib.Path, name: str, body: str) -> pathlib.Path:
    src = base / name
    (src / "scripts" / "__pycache__").mkdir(parents=True)
    (src / "SKILL.md").write_bytes(f"---\nname: giterview\n---\n{body}\n".encode("utf-8"))
    (src / "scripts" / "analyze_repo.py").write_bytes(f"BODY = {body!r}\n".encode("utf-8"))
    (src / "scripts" / "__pycache__" / "analyze_repo.cpython-39.pyc").write_bytes(b"bytecode")
    return src


def _run_node(*args: str) -> str:
    assert NODE is not None
    res = subprocess.run(
        [NODE, NODE_CLI, *args], capture_output=True, text=True, encoding="utf-8", check=True
    )
    return res.stdout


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


class TestInstallUpgrades(unittest.TestCase):
    """Copied installs carry a version marker so re-running the installer can upgrade them safely."""

    def test_digest_format_is_pinned(self) -> None:
        # LEGACY_RELEASE_DIGESTS in both installers depend on this exact algorithm.
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_skill(pathlib.Path(tmp), "skill", "v1")
            (root / install.MARKER_NAME).write_bytes(b"ignored")
            self.assertEqual(install._skill_files(root), ["SKILL.md", "scripts/analyze_repo.py"])
            self.assertEqual(
                install.skill_tree_digest(root),
                "sha256:5f29b9ae309290da9d68cb5ba860e66d315275544faed738a660af2bd4872af4",
            )

    def test_copy_writes_marker_without_bytecode_and_rerun_is_noop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = _make_skill(pathlib.Path(tmp), "src", "v1")
            dest = pathlib.Path(tmp) / "home" / "skills" / "giterview"
            self.assertIn("copied:", install.install_to_target(src, dest, copy_mode=True, version="1.0.0"))
            self.assertFalse((dest / "scripts" / "__pycache__").exists())
            marker = install.read_install_marker(dest)
            self.assertEqual(marker, {"version": "1.0.0", "digest": install.skill_tree_digest(src)})
            self.assertIn(
                "unchanged (up to date, v1.0.0)",
                install.install_to_target(src, dest, copy_mode=True, version="1.0.0"),
            )

    def test_pristine_copy_is_upgraded_but_modified_copy_is_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            old_src, new_src = _make_skill(base, "old", "v1"), _make_skill(base, "new", "v2")
            dest = base / "home" / "skills" / "giterview"
            install.install_to_target(old_src, dest, copy_mode=True, version="1.0.0")

            dry = install.install_to_target(new_src, dest, copy_mode=True, dry_run=True, version="1.1.0")
            self.assertIn("dry-run (upgrade v1.0.0 -> v1.1.0, copy)", dry)
            self.assertEqual(install.skill_tree_digest(dest), install.skill_tree_digest(old_src))

            msg = install.install_to_target(new_src, dest, copy_mode=True, version="1.1.0")
            self.assertIn("upgraded v1.0.0 -> v1.1.0, copied:", msg)
            self.assertEqual(install.skill_tree_digest(dest), install.skill_tree_digest(new_src))

            (dest / "SKILL.md").write_bytes(b"local edits\n")
            msg = install.install_to_target(old_src, dest, copy_mode=True, version="1.2.0")
            self.assertIn("skipped (modified since install", msg)
            self.assertEqual((dest / "SKILL.md").read_bytes(), b"local edits\n")

            install.install_to_target(old_src, dest, copy_mode=True, force=True, version="1.2.0")
            self.assertEqual(install.skill_tree_digest(dest), install.skill_tree_digest(old_src))

    def test_newer_install_is_not_downgraded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            dest = base / "home" / "skills" / "giterview"
            install.install_to_target(_make_skill(base, "future", "v9"), dest, copy_mode=True, version="9.0.0")
            msg = install.install_to_target(_make_skill(base, "old", "v1"), dest, copy_mode=True, version="1.0.0")
            self.assertIn("skipped (installed v9.0.0 is newer than v1.0.0", msg)

    def test_unmarked_copy_needs_force_unless_it_is_a_known_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            legacy, src = _make_skill(base, "legacy", "v0"), _make_skill(base, "src", "v1")
            dest = base / "home" / "skills" / "giterview"
            shutil.copytree(legacy, dest)  # what a pre-marker release left behind

            msg = install.install_to_target(src, dest, copy_mode=True, version="1.0.0")
            self.assertIn("skipped (exists without a giterview version marker", msg)

            known = {install.skill_tree_digest(legacy): "0.9.0"}
            with mock.patch.object(install, "LEGACY_RELEASE_DIGESTS", known):
                msg = install.install_to_target(src, dest, copy_mode=True, version="1.0.0")
            self.assertIn("upgraded v0.9.0 -> v1.0.0, copied:", msg)

    def test_legacy_digests_match_between_installers(self) -> None:
        node_text = (REPO_ROOT / "bin" / "giterview.mjs").read_text(encoding="utf-8")
        node_block = node_text.split("LEGACY_RELEASE_DIGESTS = new Map([", 1)[1].split("]);", 1)[0]
        node_pairs = dict(
            (item.split('"')[1], item.split('"')[3]) for item in node_block.split("[")[1:]
        )
        self.assertEqual(node_pairs, install.LEGACY_RELEASE_DIGESTS)
        self.assertIn("0.1.0", node_pairs.values())

    @unittest.skipIf(NODE is None, "node not installed")
    def test_node_and_python_installers_share_marker_and_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            home = base / "home"
            dest = install.default_agent_targets(home)["grok"]
            source_digest = install.skill_tree_digest(install.repo_skill_source())

            # Node copy -> Python reads the marker and agrees on the digest.
            self.assertIn("[grok] copied:", _run_node("install", "--agents", "grok", "--home", str(home)))
            marker = install.read_install_marker(dest)
            self.assertIsNotNone(marker)
            self.assertEqual(marker["digest"], install.skill_tree_digest(dest))
            self.assertEqual(marker["digest"], source_digest)
            self.assertIn("unchanged (up to date", _run_node("install", "--agents", "grok", "--home", str(home)))

            # A pristine older copy written by the Python installer is upgraded by Node.
            install.uninstall_from_target(dest)
            install.install_to_target(_make_skill(base, "old", "v0"), dest, copy_mode=True, version="0.0.1")
            out = _run_node("install", "--agents", "grok", "--home", str(home))
            self.assertIn("[grok] upgraded v0.0.1 -> v", out)
            self.assertEqual(install.skill_tree_digest(dest), source_digest)

            # Node keeps modified and newer copies unless --force is given.
            (dest / "SKILL.md").write_bytes(b"local edits\n")
            self.assertIn("skipped (modified since install", _run_node("install", "--agents", "grok", "--home", str(home)))
            install.uninstall_from_target(dest)
            install.install_to_target(_make_skill(base, "future", "v9"), dest, copy_mode=True, version="99.0.0")
            out = _run_node("install", "--agents", "grok", "--home", str(home))
            self.assertIn("skipped (installed v99.0.0 is newer than", out)
            self.assertIn("[grok] copied:", _run_node("install", "--agents", "grok", "--force", "--home", str(home)))

    def test_manifest_versions_stay_in_sync(self) -> None:
        paths = (
            "package.json",
            "plugin.json",
            ".claude-plugin/plugin.json",
            ".claude-plugin/marketplace.json",
        )
        versions = {}
        for rel in paths:
            doc = json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))
            versions[rel] = doc["plugins"][0]["version"] if rel.endswith("marketplace.json") else doc["version"]
        self.assertEqual(len(set(versions.values())), 1, f"Manifest version mismatch: {versions}")

    @unittest.skipIf(NODE is None, "node not installed")
    def test_node_cli_link_idempotency_and_analyze_arg_passthrough(self) -> None:
        assert NODE is not None
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp) / "home"
            out1 = _run_node("install", "--agents", "grok", "--link", "--home", str(home))
            self.assertIn("[grok] linked", out1)
            out2 = _run_node("install", "--agents", "grok", "--link", "--home", str(home))
            self.assertIn("[grok] unchanged (already linked)", out2)
            _run_node("install", "--agents", "grok", "--uninstall", "--home", str(home))

        res = subprocess.run(
            [NODE, NODE_CLI, "analyze", "-v"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertNotEqual(res.returncode, 0, "analyze -v must pass through to analyzer, not print CLI version")
        self.assertIn("unrecognized arguments: -v", res.stderr)

    @unittest.skipIf(NODE is None, "node not installed")
    def test_node_cli_help_localizes_for_eight_languages(self) -> None:
        assert NODE is not None
        expectations = {
            "ko": "사용법:",
            "ja": "使い方:",
            "zh": "用法:",
            "es": "Uso:",
            "pt": "Opções de instalação:",
            "de": "Verwendung:",
            "fr": "Utilisation :",
            "en": "Usage:",
        }
        for lang, marker in expectations.items():
            env = os.environ.copy()
            env["GITERVIEW_LANG"] = lang
            res = subprocess.run(
                [NODE, NODE_CLI, "--help"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                check=True,
            )
            self.assertIn(marker, res.stdout)


if __name__ == "__main__":
    unittest.main()
