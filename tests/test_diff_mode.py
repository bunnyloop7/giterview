"""Tests for --diff (worktree & range) analysis and session log continuity signals."""

from __future__ import annotations

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "giterview" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(REPO_ROOT / "tests"))

import analyze_repo  # noqa: E402
from test_security import GIT, GitFixture  # noqa: E402


def _write(base: pathlib.Path, rel: str, content: str) -> pathlib.Path:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


@unittest.skipUnless(GIT, "git executable not found")
class TestDiffModeAndSessionLog(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name)
        self.fx = GitFixture(self.base)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.fx.git(self.repo, "init", "-q")
        _write(
            self.repo,
            "src/api.py",
            "import os\nfrom fastapi import APIRouter\n\n"
            'router = APIRouter(prefix="/orders")\n\n'
            '@router.get("/")\ndef list_orders():\n    return os.getenv("ORDERS_DSN")\n',
        )
        _write(self.repo, ".github/workflows/ci.yml", "name: CI\n")
        self.fx.git(self.repo, "add", "-A")
        self.fx.git(self.repo, "commit", "-q", "-m", "feat: initial orders api")
        self.base_head = self.fx.head(self.repo)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, *args: str) -> Any:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = analyze_repo.main([str(self.repo), *args])
        return code, out.getvalue(), err.getvalue()

    def test_worktree_diff_captures_tracked_untracked_dotdirs_and_hides_secrets(self) -> None:
        # Clean worktree first.
        clean = analyze_repo.analyze_diff(str(self.repo), "WORKTREE")
        self.assertEqual(clean["diff"]["files_total"], 0)

        # Modify tracked source, dot-dir workflow, test fixture, untracked source, and sensitive .env.
        _write(
            self.repo,
            "src/api.py",
            "import os\nfrom fastapi import APIRouter\n\n"
            'router = APIRouter(prefix="/orders")\n\n'
            '@router.get("/")\ndef list_orders():\n    return os.getenv("ORDERS_DSN")\n\n'
            '@router.post("/checkout")\ndef checkout():\n    # ``` breakout attempt\n'
            '    return os.getenv("PAYMENT_URL")\n',
        )
        _write(self.repo, ".github/workflows/ci.yml", "name: CI\non: [push]\n")
        _write(self.repo, "tests/test_api.py", 'def test_x():\n    return os.getenv("FAKE_TEST_ENV")\n')
        _write(self.repo, "src/worker.py", "def run_worker():\n    return 42\n")
        _write(self.repo, ".env", "PAYMENT_URL=https://user:supersecret@pay.example.com\n")

        report = analyze_repo.analyze_diff(str(self.repo), "WORKTREE")
        d = report["diff"]
        paths = {f["path"] for f in d["files"]}
        self.assertIn("src/api.py", paths)
        self.assertIn("src/worker.py", paths)
        self.assertIn(".github/workflows/ci.yml", paths)
        self.assertNotIn(".env", paths)
        self.assertEqual(d["sensitive_files"]["paths"], [".env"])

        env_names = {e["name"] for e in d["touched_env_vars"]}
        self.assertIn("PAYMENT_URL", env_names)
        self.assertNotIn("FAKE_TEST_ENV", env_names)

        routes = {(r["method"], r["path"]) for r in d["touched_routes"]}
        self.assertIn(("POST", "/orders/checkout"), routes)

        md = analyze_repo.render_diff_markdown(report, max_chars=0)
        self.assertNotIn("supersecret", md)
        self.assertIn("## Sensitive Files Touched", md)
        self.assertIn("`run_worker`", md)
        self.assertEqual(sum(1 for line in md.splitlines() if line.lstrip().startswith("```")) % 2, 0)

    def test_range_diff_commits_json_budget_and_single_ref_expansion(self) -> None:
        _write(
            self.repo,
            "src/api.py",
            "import os\nfrom fastapi import APIRouter\n\n"
            'router = APIRouter(prefix="/orders")\n\n'
            '@router.get("/")\ndef list_orders():\n    return os.getenv("ORDERS_DSN")\n\n'
            '@router.delete("/{order_id}")\ndef cancel_order(order_id: str):\n    return order_id\n',
        )
        self.fx.git(self.repo, "add", "src/api.py")
        self.fx.git(self.repo, "commit", "-q", "-m", "feat: add cancel_order endpoint")

        report = analyze_repo.analyze_diff(str(self.repo), "HEAD~1")
        d = report["diff"]
        self.assertEqual(d["mode"], "range")
        self.assertEqual(d["spec"], "HEAD~1..HEAD")
        self.assertEqual(d["commits_total"], 1)
        self.assertIn("cancel_order", d["commits"][0]["subject"])
        self.assertEqual([f["path"] for f in d["files"]], ["src/api.py"])

        code, out, err = self.run_cli("--diff", f"{self.base_head}..HEAD", "--format", "json", "--max-chars", "450")
        self.assertEqual(code, 0, err)
        self.assertLessEqual(len(out.strip()), 450)
        parsed = json.loads(out)
        self.assertEqual(parsed["diff"]["files_total"], 1)

    def test_diff_rejects_injection_specs_and_conflicting_flags(self) -> None:
        for bad_spec in ("--exec=calc", "-u", "HEAD@{0}", "a..b..c", "main HEAD", "../outside"):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    analyze_repo._validate_diff_spec(bad_spec)

        code, _, err = self.run_cli("--diff", "nonexistent-branch-xyz")
        self.assertEqual(code, 1)
        self.assertIn("Unknown commit or ref", err)

        for args in (
            ["--diff", "--check-cache-only"],
            ["--diff", "--scope", "orders"],
            ["--diff", "--verify-map"],
        ):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    analyze_repo.parse_args([str(self.repo), *args])
                self.assertEqual(ctx.exception.code, 2)

    def test_inspect_cache_reports_log_exists_in_hit_and_miss_markdown(self) -> None:
        head = self.base_head
        _write(
            self.repo,
            ".giterview/map.md",
            f"---\nschema_version: 1\nhead_commit: {head}\n---\n# Map\n### D1. API\n- `src/api.py:L6-L8` (`list_orders`)\n",
        )
        no_log = analyze_repo.analyze_repository(str(self.repo), check_cache_only=True)
        self.assertTrue(no_log["cache_hit_fast_exit"])
        self.assertFalse(no_log["meta"]["cache"]["log_exists"])
        self.assertNotIn("Session Log", analyze_repo.render_markdown(no_log))

        _write(self.repo, ".giterview/log.md", "## Session 2026-12-09 | mode: interview | level: 3\n")
        with_log = analyze_repo.analyze_repository(str(self.repo), check_cache_only=True)
        self.assertTrue(with_log["cache_hit_fast_exit"])
        self.assertTrue(with_log["meta"]["cache"]["log_exists"])
        self.assertIn("Session Log", analyze_repo.render_markdown(with_log))


if __name__ == "__main__":
    unittest.main()
