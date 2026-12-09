"""Tests for deterministic offline HTML tour export (--export-html) and XSS/symlink safety."""

from __future__ import annotations

import contextlib
import html.parser
import io
import json
import os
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
class TestExportHtml(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name)
        self.fx = GitFixture(self.base)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.fx.git(self.repo, "init", "-q")
        _write(
            self.repo,
            "src/core.py",
            "def run_engine():\n    return 'ok'\n",
        )
        self.fx.git(self.repo, "add", "-A")
        self.fx.git(self.repo, "commit", "-q", "-m", "feat: core engine")
        self.head = self.fx.head(self.repo)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, *args: str) -> Any:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = analyze_repo.main([str(self.repo), *args])
        return code, out.getvalue(), err.getvalue()

    def _sample_map(self, extra: str = "") -> str:
        return (
            f"---\nschema_version: 1\nrepo: demo\nhead_commit: {self.head}\n"
            f"analyzed_at: 2026-12-09T09:00:00Z\nlanguage: ko\nscope: full-repo\n---\n\n"
            "# Architecture Map: demo\n\n"
            "## 1. System Overview & Boundaries\n"
            "- **Purpose**: Demo engine.\n\n"
            "## 2. How It Runs\n"
            "- **Start Commands**: `npm run dev` -> `vite`\n\n"
            "## 3. Core Modules & Dependency Flow\n"
            "```mermaid\nflowchart LR\n"
            '  m0["src/web"] -->|4| m1["src/core"]\n'
            '  m1 -->|2| m2["src/db"]\n'
            "```\n\n"
            "## 4. Architectural Decisions (D1–D2)\n\n"
            "### D1. Core Engine\n"
            "- **Problem**: Keep startup fast.\n"
            "- **Constraints**: Zero third-party deps.\n"
            "- **Actual Design**: Run `run_engine` directly.\n"
            "- **Alternatives & Tradeoffs**: Plugins add startup overhead.\n"
            "- **Failure Modes & Limits**: Large inputs need chunking.\n"
            f"- **Evidence**: `src/core.py:L1-L2` (`run_engine`), commit `{self.head[:7]}`\n"
            "- **Interview Progression Prompts**:\n"
            "  - *Initial prompt*: How would you keep startup fast?\n"
            "  - *Constraint step 1*: No third-party packages allowed.\n"
            "  - *Constraint step 2*: Inputs can grow 100x.\n"
            "  - *Hint*: Minimize imports.\n"
            "  - *Choices (A/B/C)*: A) Direct runner B) Plugin loader C) Daemon\n"
            f"{extra}\n"
        )

    def test_export_html_renders_verified_offline_tour_with_svg_and_quiz(self) -> None:
        _write(self.repo, ".giterview/map.md", self._sample_map())
        code, out, err = self.run_cli("--export-html", "--format", "json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        ex = data["export"]
        self.assertEqual(ex["decisions"], 1)
        self.assertTrue(ex["has_diagram"])
        self.assertTrue(ex["verification"]["ok"])

        html_path = self.repo / ".giterview" / "tour.html"
        self.assertTrue(html_path.is_file())
        html_text = html_path.read_text(encoding="utf-8")
        self.assertIn("default-src 'none'", html_text)
        self.assertIn("Verified PASS", html_text)
        self.assertIn('<svg class="module-svg"', html_text)
        self.assertIn("src/web", html_text)
        self.assertIn("Reveal Actual Design", html_text)
        self.assertIn("+ Constraint 1", html_text)
        self.assertIn("data-min-level=\"4\"", html_text)
        self.assertIn("review before running", html_text)

    def test_export_html_escapes_xss_payloads_and_supports_stdout(self) -> None:
        xss = (
            "\n### D2. <script>alert(1)</script> & <img src=x onerror=alert(2)>\n"
            '- **Problem**: "><svg onload=alert(3)> `<code>` **bold**\n'
            "- **Actual Design**: Safe `<iframe src=javascript:alert(4)>` handling.\n"
            "- **Evidence**: `src/core.py:L1-L2` (`run_engine`)\n"
        )
        _write(self.repo, ".giterview/map.md", self._sample_map(xss))
        code, out, err = self.run_cli("--export-html", "--output", "-")
        self.assertEqual(code, 0, err)
        self.assertTrue(out.lstrip().startswith("<!DOCTYPE html>"))
        self.assertFalse((self.repo / ".giterview" / "tour.html").exists())
        for forbidden in ("<script>alert(1)", "<img ", "<svg onload", "<iframe "):
            self.assertNotIn(forbidden, out)
        # Parse the rendered HTML with stdlib HTMLParser to verify zero injected tags or on* attributes.
        seen_tags = []
        event_attrs = []

        class _AuditParser(html.parser.HTMLParser):
            def handle_starttag(self, tag: str, attrs: Any) -> None:
                seen_tags.append(tag.lower())
                for k, _ in attrs:
                    if k.lower().startswith("on"):
                        event_attrs.append((tag, k))

        _AuditParser().feed(out)
        self.assertEqual(event_attrs, [])
        self.assertNotIn("img", seen_tags)
        self.assertNotIn("iframe", seen_tags)
        self.assertEqual(seen_tags.count("script"), 1)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", out)
        self.assertIn("&lt;img src=x onerror=alert(2)&gt;", out)
        self.assertIn("<strong>bold</strong>", out)

    def test_export_html_blocks_tracked_cache_and_conflicting_flags(self) -> None:
        _write(self.repo, ".giterview/map.md", self._sample_map())
        self.fx.git(self.repo, "add", "-f", ".giterview/map.md")
        self.fx.git(self.repo, "commit", "-q", "-m", "chore: track map")
        code, _, err = self.run_cli("--export-html")
        self.assertEqual(code, 1)
        self.assertIn("tracked by Git", err)

        for args in (
            ["--output", "out.html"],
            ["--allow-unverified"],
            ["--export-html", "--diff"],
            ["--export-html", "--verify-map"],
        ):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    analyze_repo.parse_args([str(self.repo), *args])
                self.assertEqual(ctx.exception.code, 2)

    def test_export_html_preserves_last_good_on_verification_fail_and_allows_override(self) -> None:
        _write(self.repo, ".giterview/map.md", self._sample_map())
        code, _, err = self.run_cli("--export-html")
        self.assertEqual(code, 0, err)
        tour_path = self.repo / ".giterview" / "tour.html"
        last_good = tour_path.read_text(encoding="utf-8")
        self.assertIn("Verified PASS", last_good)

        # Break a citation in map.md; default export must refuse (exit 3) and keep last-good bytes intact.
        broken = self._sample_map("\n### D2. Broken\n- **Evidence**: `src/does_not_exist.py:L1-L5`\n")
        _write(self.repo, ".giterview/map.md", broken)
        code, out, err = self.run_cli("--export-html")
        self.assertEqual(code, 3)
        self.assertIn("existing output preserved", err)
        self.assertEqual(tour_path.read_text(encoding="utf-8"), last_good)

        code, out, err = self.run_cli("--export-html", "--format", "json")
        self.assertEqual(code, 3, err)
        payload = json.loads(out)
        self.assertFalse(payload["export"]["ok"])
        self.assertFalse(payload["export"]["written"])
        self.assertEqual(tour_path.read_text(encoding="utf-8"), last_good)

        # Explicit --allow-unverified writes atomically with a FAIL badge and leaves no temp files behind.
        code, _, err = self.run_cli("--export-html", "--allow-unverified")
        self.assertEqual(code, 0, err)
        updated = tour_path.read_text(encoding="utf-8")
        self.assertIn("Verification FAIL", updated)
        leftovers = [p.name for p in (self.repo / ".giterview").iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_skill_md_stays_under_compaction_size_budget(self) -> None:
        skill_path = REPO_ROOT / "skills" / "giterview" / "SKILL.md"
        text = skill_path.read_text(encoding="utf-8")
        # Keep SKILL.md under 20,000 chars so agents that truncate re-attached skills after
        # context compaction do not lose the interview rules or verification checklist.
        self.assertLessEqual(len(text), 20000, f"SKILL.md is {len(text)} chars (> 20000)")
        self.assertIn("mode-templates.md", text)

    def test_export_html_refuses_symlink_output(self) -> None:
        _write(self.repo, ".giterview/map.md", self._sample_map())
        victim = _write(self.base, "victim.txt", "keep")
        link = self.base / "out_link.html"
        try:
            os.symlink(victim, link)
        except (OSError, NotImplementedError):
            self.skipTest("file symlinks are not available")
        code, _, err = self.run_cli("--export-html", "--output", str(link))
        self.assertEqual(code, 1)
        self.assertIn("symlink", err)
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
