"""Tests for map citation verification (--verify-map) and per-topic map caches (--scope)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "giterview" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(REPO_ROOT / "tests"))

import analyze_repo  # noqa: E402
from test_security import GIT, GitFixture  # noqa: E402

ENGINE_PY = (
    "import os\n"
    "\n"
    "\n"
    "class Engine:\n"
    "    def run(self):\n"
    "        return os.getcwd()\n"
    "\n"
    "\n"
    "def helper():\n"
    "    return 1\n"
)


def _write(base: pathlib.Path, rel: str, content: str) -> pathlib.Path:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _map(head: str, body: str) -> str:
    return f"---\nschema_version: 1\nhead_commit: {head}\nscope: full-repo\n---\n\n# Map\n\n### D1. Engine\n{body}\n"


def _problems(result: Dict[str, Any], severity: str) -> List[str]:
    return [f"{i['citation']} :: {i['problem']}" for i in result["issues"] if i["severity"] == severity]


@unittest.skipUnless(GIT, "git executable not found")
class TestVerifyMapText(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name)
        self.fx = GitFixture(self.base)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.fx.git(self.repo, "init", "-q")
        _write(self.repo, "src/engine.py", ENGINE_PY)
        _write(self.repo, "src/util/helpers.py", "def helper():\n    return 2\n")
        _write(self.repo, "lib/helpers.py", "def other():\n    return 3\n")
        _write(self.repo, "README.md", "# Demo\n")
        self.fx.git(self.repo, "add", "-A")
        self.fx.git(self.repo, "commit", "-q", "-m", "feat: engine")
        self.head = self.fx.head(self.repo)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def verify(self, body: str, head: str = "") -> Dict[str, Any]:
        text = _map(head or self.head, body)
        return analyze_repo.verify_map_text(self.repo, text, True, self.head)

    def test_correct_citations_pass(self) -> None:
        result = self.verify(
            f"- Evidence: `src/engine.py:L4-L6` (`Engine`, `Engine.run()`), `L9-L10` (`helper`)\n"
            f"- Commit: `{self.head[:7]}` and full `{self.head}`\n"
            f"- Paths: `src/util/`, `src/engine.py`, `README.md`, GitHub style `src/engine.py#L9`\n"
        )
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["errors"], 0)
        self.assertEqual(result["checked"]["line_ranges"], 3)
        self.assertEqual(result["checked"]["symbols"], 3)
        self.assertEqual(result["checked"]["commits"], 2)
        self.assertEqual(result["decisions"], 1)
        self.assertTrue(result["head_commit_matches"])

    def test_wrong_citations_are_errors(self) -> None:
        result = self.verify(
            "- Missing file: `src/nope.py:L1-L3`\n"
            "- Past end: `src/engine.py:L9-L99`\n"
            "- Missing symbol: `src/engine.py:L1-L10` (`DoesNotExist`)\n"
            "- Directory with lines: `src/util:L1`\n"
            "- Unknown commit: `deadbee1234`\n"
            "- Escapes: `../outside.py:L1`, `/etc/passwd:L1`, `.git/config:L1`\n"
            "- Ambiguous name: `helpers.py:L1`\n"
        )
        self.assertFalse(result["ok"])
        errors = "\n".join(_problems(result, "error"))
        self.assertIn("src/nope.py:L1-L3 :: file not found", errors)
        self.assertIn("src/engine.py:L9-L99 :: line range ends past the end of the file (10 lines)", errors)
        self.assertIn("DoesNotExist :: symbol not found", errors)
        self.assertIn("src/util:L1 :: a directory cannot carry line numbers", errors)
        self.assertIn("deadbee1234 :: commit not found", errors)
        self.assertIn("../outside.py:L1 :: path is absolute, outside the repository", errors)
        self.assertIn("/etc/passwd:L1 :: path is absolute", errors)
        self.assertIn(".git/config:L1 :: path is absolute, outside the repository, or inside .git", errors)
        self.assertIn("helpers.py:L1 :: ambiguous file name", errors)
        self.assertEqual(result["errors"], 9)

    def test_soft_problems_are_warnings(self) -> None:
        result = self.verify(
            "- Drifted symbol: `src/engine.py:L1-L2` (`helper`)\n"
            "- Short name: `engine.py:L4-L5` (`Engine`)\n"
            "- Generated output: `dist/bundle.js`\n"
            "- Prose that only looks like a path: `os.path`, `read/write`\n",
            head="0" * 40,
        )
        self.assertTrue(result["ok"], result["issues"])
        warnings = "\n".join(_problems(result, "warning"))
        self.assertIn("helper :: appears at L9", warnings)
        self.assertIn("engine.py:L4-L5 :: resolved to `src/engine.py`", warnings)
        self.assertIn("dist/bundle.js :: path not found", warnings)
        self.assertIn("head_commit :: front matter head_commit is not HEAD", warnings)
        self.assertNotIn("os.path", warnings)
        self.assertNotIn("read/write", warnings)
        self.assertFalse(result["head_commit_matches"])

    def test_fenced_blocks_and_unrelated_spans_are_ignored(self) -> None:
        result = self.verify(
            "```mermaid\nflowchart TD\n  A[`src/fake.py:L1`] --> B\n```\n"
            "- Not symbols of the file: `src/engine.py:L4` then text `DoesNotExist`\n"
            "- A flag resets the association: `src/engine.py:L4`, `--verbose`, `AlsoMissing`\n"
            "- Plain numbers are not SHAs: `1234567`; hex-only words neither: `defaced`\n"
        )
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["checked"]["commits"], 0)
        self.assertEqual(result["checked"]["symbols"], 0)

    def test_ref_named_like_a_sha_cannot_vouch_for_a_fake_commit(self) -> None:
        fake = "abcdef1234"
        if self.head.startswith(fake):  # astronomically unlikely
            self.skipTest("HEAD happens to start with the fake SHA")
        self.fx.git(self.repo, "tag", fake)
        self.fx.git(self.repo, "branch", "fedcba9876")
        result = self.verify(f"- Commits: `{fake}`, `fedcba9876`\n")
        errors = "\n".join(_problems(result, "error"))
        self.assertIn(f"{fake} :: commit not found", errors)
        self.assertIn("fedcba9876 :: commit not found", errors)

    def test_non_commit_object_is_reported(self) -> None:
        tree = self.fx.git(self.repo, "rev-parse", "HEAD^{tree}").stdout.decode().strip()
        result = self.verify(f"- Commit: `{tree[:12]}`\n")
        self.assertIn("names a tree, blob, or tag object, not a commit", "\n".join(_problems(result, "error")))

    def test_linked_cited_file_is_not_read(self) -> None:
        outside = _write(self.base, "secret.py", "SECRET = 1\n" * 50)
        link = self.repo / "src" / "linked.py"
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            self.skipTest("file symlinks are not available")
        result = self.verify("- `src/linked.py:L40-L45` (`SECRET`)\n")
        self.assertTrue(result["ok"], result["issues"])
        self.assertIn("src/linked.py:L40-L45 :: a link or special file; not checked", "\n".join(_problems(result, "warning")))
        self.assertEqual(result["checked"]["symbols"], 0)

    def test_sensitive_files_are_named_but_never_read(self) -> None:
        _write(self.repo, ".env", "API_TOKEN=super-secret\n")
        _write(self.repo, "config/credentials.json", '{"token": "x"}\n')
        reads: List[str] = []
        real_read = analyze_repo.read_text_safely

        def spy(path: Any, *args: Any, **kwargs: Any) -> Any:
            reads.append(pathlib.Path(path).name)
            return real_read(path, *args, **kwargs)

        with mock.patch.object(analyze_repo, "read_text_safely", side_effect=spy):
            result = self.verify(
                "- Settings live in `.env` (see `config/credentials.json`, `credentials.json`)\n"
                "- Leak attempt: `.env:L1` (`API_TOKEN`) then `config/credentials.json:L1`\n"
            )
        errors = "\n".join(_problems(result, "error"))
        self.assertIn(".env:L1 :: a sensitive file (secrets) is never opened", errors)
        self.assertIn("config/credentials.json:L1 :: a sensitive file (secrets) is never opened", errors)
        self.assertEqual(result["errors"], 2, result["issues"])
        self.assertEqual(result["checked"]["symbols"], 0)
        self.assertNotIn(".env", reads)
        self.assertNotIn("credentials.json", reads)

    def test_non_git_folder_skips_commit_checks(self) -> None:
        plain = self.base / "plain"
        _write(plain, "app/main.py", "def main():\n    pass\n")
        text = "---\nhead_commit: non-git\n---\n### D1. Main\n- `app/main.py:L1-L2` (`main`), commit `abc1234`\n"
        result = analyze_repo.verify_map_text(plain, text, False, None)
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["checked"]["commits"], 0)
        self.assertIn("not a Git repository", result["commit_check_note"])
        self.assertEqual(result["checked"]["symbols"], 1)


@unittest.skipUnless(GIT, "git executable not found")
class TestScopedCacheAndCli(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name)
        self.fx = GitFixture(self.base)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.fx.git(self.repo, "init", "-q")
        _write(self.repo, "src/engine.py", ENGINE_PY)
        self.fx.git(self.repo, "add", "-A")
        self.fx.git(self.repo, "commit", "-q", "-m", "feat: engine")
        self.head = self.fx.head(self.repo)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, *args: str) -> Any:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = analyze_repo.main([str(self.repo), *args])
        return code, out.getvalue(), err.getvalue()

    def test_normalize_scope(self) -> None:
        self.assertIsNone(analyze_repo.normalize_scope(None))
        self.assertIsNone(analyze_repo.normalize_scope(" Full "))
        self.assertEqual(analyze_repo.normalize_scope("Auth Flow / Login!"), "auth-flow-login")
        korean_a = analyze_repo.normalize_scope("인증 흐름")
        korean_b = analyze_repo.normalize_scope("결제 흐름")
        self.assertRegex(korean_a or "", r"^topic-[0-9a-f]{8}$")
        self.assertNotEqual(korean_a, korean_b)
        self.assertNotEqual(analyze_repo.normalize_scope("api 인증"), analyze_repo.normalize_scope("api 결제"))
        long_slug = analyze_repo.normalize_scope("x" * 200) or ""
        self.assertLessEqual(len(long_slug), 48)
        self.assertRegex(long_slug, r"^[a-z0-9][a-z0-9-]*$")
        # Long topics sharing their first 48 characters must not share a cache file.
        base = "authentication and authorization flow for the admin console part "
        one, two = analyze_repo.normalize_scope(base + "one"), analyze_repo.normalize_scope(base + "two")
        self.assertNotEqual(one, two)
        for slug in (one, two):
            self.assertLessEqual(len(slug or ""), 48)
            self.assertRegex(analyze_repo.map_file_name(slug), analyze_repo.SCOPED_MAP_FILE_RE)

    def test_verified_scoped_map_is_reused_without_touching_the_full_map(self) -> None:
        good = _map(self.head, "- `src/engine.py:L4-L6` (`Engine`)")
        _write(self.repo, ".giterview/map.auth-flow.md", good)
        report = analyze_repo.analyze_repository(str(self.repo), check_cache_only=True, scope="Auth Flow")
        self.assertTrue(report["cache_hit_fast_exit"])
        cache = report["meta"]["cache"]
        self.assertEqual(cache["map_file"], "map.auth-flow.md")
        self.assertTrue(cache["verification"]["ok"])
        self.assertIn("auth-flow", cache["scoped_maps"])
        self.assertIn("map.auth-flow.md", analyze_repo.render_markdown(report))

        whole = analyze_repo.analyze_repository(str(self.repo), check_cache_only=True)
        self.assertFalse(whole["cache_hit_fast_exit"])
        self.assertFalse(whole["meta"]["cache"]["map_exists"])
        self.assertIn("auth-flow", analyze_repo.render_markdown(whole))

    def test_large_map_above_16kb_still_hits_cache_and_oversized_map_reports_reason(self) -> None:
        # Multi-byte UTF-8 maps with How It Runs + 8-10 decisions commonly exceed 16 KiB.
        padding = "\n".join(f"- 설명 항목 {i}: 아키텍처와 제약 사항을 상세히 정리합니다." for i in range(350))
        large_map = _map(self.head, f"- `src/engine.py:L4-L6` (`Engine`)\n{padding}")
        self.assertGreater(len(large_map.encode("utf-8")), 16 * 1024)
        self.assertLess(len(large_map.encode("utf-8")), analyze_repo.MAP_MAX_BYTES)
        _write(self.repo, ".giterview/map.md", large_map)

        report = analyze_repo.analyze_repository(str(self.repo), check_cache_only=True)
        self.assertTrue(report["cache_hit_fast_exit"])
        self.assertTrue(report["meta"]["cache"]["cache_valid"])
        self.assertTrue(report["meta"]["cache"]["verification"]["ok"])

        oversized = _map(self.head, "x" * (analyze_repo.MAP_MAX_BYTES + 1024))
        _write(self.repo, ".giterview/map.md", oversized)
        too_big = analyze_repo.analyze_repository(str(self.repo), check_cache_only=True)
        self.assertFalse(too_big["cache_hit_fast_exit"])
        self.assertFalse(too_big["meta"]["cache"]["cache_valid"])
        self.assertIn("larger than", too_big["meta"]["cache"]["invalid_reason"] or "")

    def test_map_with_wrong_citations_is_not_reused(self) -> None:
        bad = _map(self.head, "- `src/engine.py:L4-L400` (`Engine`), `src/ghost.py:L1`")
        _write(self.repo, ".giterview/map.md", bad)
        report = analyze_repo.analyze_repository(str(self.repo), check_cache_only=True)
        self.assertFalse(report["cache_hit_fast_exit"])
        cache = report["meta"]["cache"]
        self.assertFalse(cache["cache_valid"])
        self.assertIn("failed verification (2 error(s))", cache["invalid_reason"])
        self.assertGreater(report["meta"]["scanned_files"], 0)
        md = analyze_repo.render_markdown(report)
        self.assertIn("**Map Verification**: `FAIL`", md)
        self.assertIn("src/ghost.py:L1", md)

    def test_verify_map_cli_exit_codes_and_json(self) -> None:
        _write(self.repo, ".giterview/map.md", _map(self.head, "- `src/engine.py:L4-L6` (`Engine`)"))
        code, out, _ = self.run_cli("--verify-map")
        self.assertEqual(code, 0, out)
        self.assertIn("`PASS`", out)
        self.assertIn("BEGIN UNTRUSTED REPOSITORY DATA nonce=", out)

        draft = _write(self.base, "draft.md", _map(self.head, "- `src/engine.py:L50` and commit `1234567`"))
        code, out, _ = self.run_cli("--verify-map", "--map-file", str(draft), "--format", "json")
        self.assertEqual(code, 3)
        data = json.loads(out)
        self.assertFalse(data["verification"]["ok"])
        self.assertEqual(data["verification"]["errors"], 2)

        code, out, _ = self.run_cli("--verify-map", "--map-file", str(draft), "--format", "json", "--max-chars", "300")
        self.assertEqual(code, 3)
        self.assertLessEqual(len(out.strip()), 300)
        self.assertFalse(json.loads(out)["verification"]["ok"])

        code, _, err = self.run_cli("--verify-map", "--scope", "missing topic")
        self.assertEqual(code, 1)
        self.assertIn("map file not found", err)

    def test_cli_rejects_conflicting_flags(self) -> None:
        for args in (["--map-file", "x.md"], ["--verify-map", "--show-commit", "abcd"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    analyze_repo.parse_args([str(self.repo), *args])
                self.assertEqual(ctx.exception.code, 2)

    def test_tracked_cache_map_is_not_verified_by_default(self) -> None:
        _write(self.repo, ".giterview/map.md", _map(self.head, "- `src/engine.py:L4`"))
        self.fx.git(self.repo, "add", "-f", ".giterview/map.md")
        self.fx.git(self.repo, "commit", "-q", "-m", "chore: track map")
        code, _, err = self.run_cli("--verify-map")
        self.assertEqual(code, 1)
        self.assertIn("tracked by Git", err)


if __name__ == "__main__":
    unittest.main()
