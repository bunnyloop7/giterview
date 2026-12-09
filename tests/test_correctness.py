"""Regression tests for analyzer correctness: history sampling, partial clones, parsers, git failures."""

from __future__ import annotations

import ast
import contextlib
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import warnings
from typing import Any, List
from unittest import mock

TESTS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "giterview" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(TESTS_DIR))

import analyze_repo  # noqa: E402
from test_security import GIT, GitFixture  # noqa: E402

UNREACHABLE_URL = "https://127.0.0.1:9/none.git"


def _write(base: pathlib.Path, rel: str, content: str) -> pathlib.Path:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8"))
    return path


def _edges(report: Any) -> set:
    return {(e["from"], e["to"]) for e in report["import_graph"]["internal_edges"]}


@unittest.skipIf(GIT is None, "git is not installed")
class TestGitHistory(unittest.TestCase):
    def test_initial_commits_are_the_five_oldest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fx = GitFixture(pathlib.Path(tmp))
            repo = fx.make_repo("history", commits=7)
            oldest = fx.git(repo, "rev-list", "--reverse", "HEAD").stdout.decode().split()[:5]

            initial = analyze_repo.analyze_repository(str(repo))["git_history"]["initial_commits"]
            self.assertEqual(len(initial), 5)
            for entry, full_sha in zip(initial, oldest):
                self.assertTrue(full_sha.startswith(entry["sha"]), (entry, full_sha))
            self.assertEqual(initial[0]["subject"], "refactor: step 0")
            self.assertEqual(initial[-1]["subject"], "refactor: step 4")

    def test_blobless_clone_with_renames_keeps_history_without_blob_fetches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            fx = GitFixture(base)
            origin = base / "origin"
            origin.mkdir()
            fx.git(origin, "init", "-q")
            fx.git(origin, "config", "uploadpack.allowFilter", "true")
            body = "".join(f"line {i}\n" for i in range(40))
            _write(origin, "pkg/old_name.py", body)
            fx.git(origin, "add", "-A")
            fx.git(origin, "commit", "-q", "-m", "feat: add module")
            # Inexact rename: detecting it would need the old blob, which a blobless clone lacks.
            fx.git(origin, "mv", "pkg/old_name.py", "pkg/new_name.py")
            _write(origin, "pkg/new_name.py", body + "line extra\n")
            fx.git(origin, "add", "-A")
            fx.git(origin, "commit", "-q", "-m", "refactor: rename module")

            clone = base / "clone"
            fx.git(base, "clone", "-q", "--filter=blob:none", origin.resolve().as_uri(), str(clone))
            promisor = fx.git(clone, "config", "--get", "remote.origin.promisor", check=False)
            if promisor.stdout.decode().strip() != "true":
                self.skipTest("git did not create a partial clone")
            pack_dir = clone / ".git" / "objects" / "pack"
            packs_before = sorted(p.name for p in pack_dir.glob("*.pack"))

            history = analyze_repo.analyze_repository(str(clone))["git_history"]
            self.assertTrue(history["partial_clone_fast_mode"])
            self.assertEqual(history["total_commits_sampled"], 2, "commit log must not fail on renames")
            self.assertIn("pkg/new_name.py", [h["path"] for h in history["hot_files"]])
            self.assertEqual(sorted(p.name for p in pack_dir.glob("*.pack")), packs_before)

    def test_non_ascii_paths_are_listed_in_hot_files(self) -> None:
        name = "src/" + chr(0xD55C) + chr(0xAE00) + "_module.py"
        with tempfile.TemporaryDirectory() as tmp:
            fx = GitFixture(pathlib.Path(tmp))
            repo = pathlib.Path(tmp) / "unicode"
            repo.mkdir()
            fx.git(repo, "init", "-q")
            for i in range(2):
                _write(repo, name, f"VALUE = {i}\n")
                fx.git(repo, "add", "-A")
                fx.git(repo, "commit", "-q", "-m", f"feat: step {i}")
            # Control: git's default quoting would hide the real name from the analyzer.
            quoted = fx.git(repo, "-c", "core.quotePath=true", "log", "--name-only", "--format=").stdout
            self.assertNotIn(name.encode("utf-8"), quoted)

            hot = analyze_repo.analyze_repository(str(repo))["git_history"]["hot_files"]
            self.assertIn(name, [h["path"] for h in hot])

    def test_run_git_forces_c_locale_for_messages(self) -> None:
        captured: dict = {}

        def fake_run(cmd: Any, *args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
            captured["env"] = kwargs.get("env", {})
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch.dict("os.environ", {"LC_ALL": "ko_KR.UTF-8", "LANGUAGE": "ko_KR"}, clear=False):
            with mock.patch.object(analyze_repo.subprocess, "run", side_effect=fake_run):
                analyze_repo.run_git(["status"])
        env = captured["env"]
        self.assertNotIn("LC_ALL", env)
        self.assertEqual(env.get("LC_CTYPE"), "ko_KR.UTF-8")
        self.assertEqual(env.get("LC_MESSAGES"), "C")
        self.assertEqual(env.get("LANGUAGE"), "C")

    def test_at_sign_filename_does_not_corrupt_partial_clone_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fx = GitFixture(pathlib.Path(tmp))
            repo = pathlib.Path(tmp) / "at_file"
            repo.mkdir()
            fx.git(repo, "init", "-q")
            _write(repo, "@@@weird.py", "X = 1\n")
            _write(repo, "src/core.py", "Y = 2\n")
            fx.git(repo, "add", "-A")
            fx.git(repo, "commit", "-q", "-m", "refactor: add files")
            fx.git(repo, "config", "remote.origin.promisor", "true")

            gh = analyze_repo.analyze_repository(str(repo))["git_history"]
            self.assertTrue(gh["partial_clone_fast_mode"])
            self.assertEqual(gh["total_commits_sampled"], 1)
            self.assertEqual(gh["architecture_commits"][0]["files_changed"], 2)


class TestParserRobustness(unittest.TestCase):
    def _base_project(self, root: pathlib.Path) -> None:
        _write(root, "app/__init__.py", "")
        _write(root, "app/core.py", "VALUE = 1\n")
        _write(root, "app/main.py", "from app.core import VALUE\n")

    def test_pathological_python_sources_do_not_abort_analysis(self) -> None:
        payloads = {
            "app/unary.py": "x = " + "-" * 100_000 + "1\n",
            "app/chain.py": "x = " + "1+" * 60_000 + "1\n",
            # NUL after the 4 KiB binary sniff window: ValueError from ast.parse before Python 3.12.
            "app/nul.py": "# pad\n" * 800 + "import app.core" + chr(0) + "\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "pathological"
            self._base_project(root)
            for rel, text in payloads.items():
                _write(root, rel, text)

            # On Windows with Python 3.9/3.10 these payloads crashed the whole process when parsed
            # on the main thread; the analyzer parses on its own large-stack thread instead.
            stack_before = threading.stack_size()
            report = analyze_repo.analyze_repository(str(root))
            self.assertEqual(threading.stack_size(), stack_before, "thread stack size must be restored")
            edges = _edges(report)
            self.assertIn(("app/main.py", "app/core.py"), edges)
            # Handled by the regex fallback, not by the last-resort per-file isolation.
            self.assertIn(("app/nul.py", "app/core.py"), edges)
            self.assertFalse([n for n in report["meta"]["notes"] if "could not be parsed" in n])

    def test_parser_exception_is_isolated_to_one_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "isolated"
            self._base_project(root)
            _write(root, "web/a.js", "import { b } from './b';\n")
            _write(root, "web/b.js", "export const b = 1;\n")
            real_parse = analyze_repo._parse_jsts_imports

            def explode_on_a(text: str, rel: str, lookup: Any, *rest: Any) -> Any:
                if rel == "web/a.js":
                    raise RecursionError("simulated parser failure")
                return real_parse(text, rel, lookup, *rest)

            with mock.patch.object(analyze_repo, "_parse_jsts_imports", side_effect=explode_on_a):
                report = analyze_repo.analyze_repository(str(root))
            self.assertIn(("app/main.py", "app/core.py"), _edges(report))
            self.assertTrue(any("web/a.js" in n for n in report["meta"]["notes"]), report["meta"]["notes"])

    def test_deeply_nested_manifest_is_skipped(self) -> None:
        payload = '{"dependencies": {"left-pad": "1"}, "x": ' + "[" * 50_000 + "]" * 50_000 + "}"
        try:
            json.loads(payload)
        except RecursionError:
            pass
        else:
            self.skipTest("json.loads accepted the nesting on this Python version")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "deepjson"
            self._base_project(root)
            _write(root, "package.json", payload)
            _write(root, "requirements.txt", "httpx>=0.27\n")

            report = analyze_repo.analyze_repository(str(root))
            names = [d["name"] for d in report["dependencies"]]
            self.assertIn("httpx", names)
            self.assertNotIn("left-pad", names)
            # Treated like any other invalid JSON, not as an unexpected parser crash.
            self.assertFalse([n for n in report["meta"]["notes"] if "could not be parsed" in n])

    def test_manifest_exception_is_isolated_to_one_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "manifests"
            self._base_project(root)
            _write(root, "package.json", '{"dependencies": {"left-pad": "1"}}')
            _write(root, "requirements.txt", "httpx>=0.27\n")
            real_loads = analyze_repo.json.loads

            def broken_loads(text: str, *args: Any, **kwargs: Any) -> Any:
                if "left-pad" in text:
                    raise MemoryError("simulated decoder failure")
                return real_loads(text, *args, **kwargs)

            with mock.patch.object(analyze_repo.json, "loads", side_effect=broken_loads):
                report = analyze_repo.analyze_repository(str(root))
            self.assertIn("httpx", [d["name"] for d in report["dependencies"]])
            self.assertTrue(any("package.json" in n for n in report["meta"]["notes"]), report["meta"]["notes"])

    def test_syntax_warnings_from_target_files_stay_quiet(self) -> None:
        source = "PATTERN = '" + chr(92) + "d'\n"
        with warnings.catch_warnings(record=True) as control:
            warnings.simplefilter("always")
            ast.parse(source)
        if not control:
            self.skipTest("this Python version does not warn on invalid escapes at parse time")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "warns"
            self._base_project(root)
            _write(root, "app/pattern.py", source)
            stderr = io.StringIO()
            with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stderr(stderr):
                warnings.simplefilter("always")
                analyze_repo.analyze_repository(str(root))
            self.assertEqual([str(w.message) for w in caught], [])
            self.assertEqual(stderr.getvalue(), "")

    def test_entrypoints_keep_dot_dirs_and_imports_stay_inside_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "paths"
            _write(root, "package.json", '{"name": "demo", "main": "./.output/server/index.mjs"}')
            _write(root, "shared/util.js", "export const u = 1;\n")
            _write(root, "web/helper.js", "export const h = 1;\n")
            _write(root, "web/app.js", "import { u } from '../../shared/util';\nimport { h } from './helper';\n")

            report = analyze_repo.analyze_repository(str(root))
            paths = [e["path"] for e in report["entrypoints"]]
            self.assertIn(".output/server/index.mjs", paths)
            self.assertNotIn("output/server/index.mjs", paths)
            edges = _edges(report)
            self.assertIn(("web/app.js", "web/helper.js"), edges)
            self.assertNotIn(("web/app.js", "shared/util.js"), edges, "../../ leaves the repository")

    def test_bin_cli_sources_kept_while_dotnet_build_bin_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "bin_demo"
            _write(root, "bin/cli.mjs", "#!/usr/bin/env node\nconsole.log('ok');\n")
            _write(root, "dotnet/obj/Debug/temp.txt", "intermediate\n")
            _write(root, "dotnet/bin/Debug/app.cs", "class Generated {}\n")

            report = analyze_repo.analyze_repository(str(root))
            lang_names = {l["name"] for l in report["meta"]["languages"]}
            self.assertIn("JavaScript", lang_names)
            self.assertNotIn("C#", lang_names)
            tree_blob = "\n".join(report["directory_tree"])
            self.assertIn("bin/", tree_blob)
            self.assertIn("cli.mjs", tree_blob)

    def test_esm_ts_js_specifier_and_python_submodule_from_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "imports"
            _write(root, "app/__init__.py", "CONST = 1\n")
            _write(root, "app/core.py", "X = 1\n")
            _write(root, "app/rel.py", "from . import core\n")
            _write(root, "app/mixed.py", "from app import core, CONST\n")
            _write(root, "src/util.ts", "export const u = 1;\n")
            _write(root, "src/shared/helper.tsx", "export const H = () => null;\n")
            _write(
                root,
                "src/index.ts",
                "import { u } from './util.js';\n"
                "import { H } from '@/shared/helper.js';\n",
            )

            report = analyze_repo.analyze_repository(str(root))
            edges = _edges(report)
            self.assertIn(("app/rel.py", "app/core.py"), edges)
            self.assertNotIn(("app/rel.py", "app/__init__.py"), edges)
            self.assertIn(("app/mixed.py", "app/core.py"), edges)
            self.assertIn(("app/mixed.py", "app/__init__.py"), edges)
            self.assertIn(("src/index.ts", "src/util.ts"), edges)
            self.assertIn(("src/index.ts", "src/shared/helper.tsx"), edges)

    def test_jsts_import_parser_is_linear_on_crafted_input(self) -> None:
        crafted = "import " * 8000 + "export " * 8000 + "\nimport { x } from './real';\n"
        lookup = {"src/real.ts": "src/real.ts", "src/real": "src/real.ts"}
        t0 = time.perf_counter()
        hits = analyze_repo._parse_jsts_imports(crafted, "src/entry.ts", lookup)
        elapsed = time.perf_counter() - t0
        self.assertEqual(hits, {"src/real.ts"})
        self.assertLess(elapsed, 1.0, f"JS/TS import scan took too long: {elapsed:.3f}s")

    def test_cli_bounds_and_cache_hit_max_chars(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                analyze_repo.parse_args(["--max-files", "0"])
            with self.assertRaises(SystemExit):
                analyze_repo.parse_args(["--max-chars", "-5"])

        report = {
            "cache_hit_fast_exit": True,
            "meta": {
                "repo_name": "demo",
                "repo_root": "/" + "a" * 300,
                "head_commit": {"short_sha": "abc1234", "date": "2026-01-01", "subject": "init"},
                "exclude_registered": True,
                "cache": {"map_path": "/demo/.giterview/map.md"},
            },
        }
        md = analyze_repo.render_markdown(report, max_chars=450)
        self.assertLessEqual(len(md), 450)
        self.assertIn("BEGIN UNTRUSTED REPOSITORY DATA nonce=", md)
        self.assertIn("END UNTRUSTED REPOSITORY DATA nonce=", md)

    def test_detect_preferred_language_supports_eight_languages(self) -> None:
        cases = {
            "ko_KR.UTF-8": "ko",
            "ja_JP.UTF-8": "ja",
            "zh_CN.UTF-8": "zh",
            "zh-TW": "zh",
            "es_ES.UTF-8": "es",
            "pt_BR.UTF-8": "pt",
            "de_DE.UTF-8": "de",
            "fr_FR.UTF-8": "fr",
            "en_US.UTF-8": "en",
        }
        for raw, expected in cases.items():
            with mock.patch.dict("os.environ", {"GITERVIEW_LANG": raw}, clear=False):
                self.assertEqual(analyze_repo.detect_preferred_language(), expected)


class TestGitFailureHandling(unittest.TestCase):
    def test_missing_git_degrades_local_analysis_and_explains_url_failures(self) -> None:
        real_find = analyze_repo.find_executable

        def without_git(name: str) -> Any:
            return None if name == "git" else real_find(name)

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "plain"
            _write(root, "src/app.py", "print('hi')\n")
            clones = pathlib.Path(tmp) / "clones"
            with mock.patch.object(analyze_repo, "find_executable", side_effect=without_git):
                report = analyze_repo.analyze_repository(str(root))
                with self.assertRaises(RuntimeError) as url_ctx:
                    analyze_repo.analyze_repository("https://example.invalid/o/r.git", clone_dir=str(clones))
                with self.assertRaises(RuntimeError) as commit_ctx:
                    analyze_repo.show_commit(str(root), "deadbeef")
            self.assertFalse(report["meta"]["is_git_repo"])
            self.assertTrue(any("git executable not found" in n for n in report["meta"]["notes"]))
            self.assertIn("no git executable", str(url_ctx.exception))
            self.assertIn("no git executable", str(commit_ctx.exception))
            self.assertFalse(clones.exists(), "nothing should be created when git is missing")

    @unittest.skipIf(GIT is None, "git is not installed")
    def test_git_timeouts_degrade_instead_of_crashing(self) -> None:
        def timeout_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout") or 1)

        with tempfile.TemporaryDirectory() as tmp:
            repo = GitFixture(pathlib.Path(tmp)).make_repo("slow", commits=2)
            with mock.patch.object(analyze_repo.subprocess, "run", side_effect=timeout_run):
                self.assertEqual(analyze_repo.run_git(["status"], cwd=repo).returncode, 124)
                report = analyze_repo.analyze_repository(str(repo))
            self.assertFalse(report["meta"]["is_git_repo"])
            self.assertGreater(report["meta"]["source_files"], 0)

    @unittest.skipIf(GIT is None, "git is not installed")
    def test_failed_or_interrupted_clones_leave_nothing_behind(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clones = pathlib.Path(tmp) / "clones"

            # A real failure (connection refused) after both clone attempts.
            with self.assertRaises(RuntimeError):
                analyze_repo.analyze_repository(UNREACHABLE_URL, clone_dir=str(clones))
            self.assertEqual(list(clones.iterdir()), [])

            # A clone killed by the timeout after it had already written part of the tree.
            real_run_git = analyze_repo.run_git
            clone_calls: List[List[str]] = []

            def killed_clone(args: List[str], cwd: Any = None, timeout: int = 0, network: bool = False) -> Any:
                if args and args[0] == "clone":
                    clone_calls.append(list(args))
                    target = pathlib.Path(args[-1])
                    (target / ".git").mkdir(parents=True)
                    (target / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
                    return subprocess.CompletedProcess(args, 124, "", "git timed out after 120s")
                return real_run_git(args, cwd=cwd, network=network)

            with mock.patch.object(analyze_repo, "run_git", side_effect=killed_clone):
                with self.assertRaises(RuntimeError) as ctx:
                    analyze_repo.analyze_repository(UNREACHABLE_URL, clone_dir=str(clones))
            self.assertIn("timed out", str(ctx.exception))
            self.assertEqual(list(clones.iterdir()), [], "no partial clone may survive a timeout")
            self.assertEqual(len(clone_calls), 1, "a timed-out clone must not be retried")

            # A leftover non-Git destination (for example from an older version) gets a clear error.
            (clones / analyze_repo.clone_slug_for_url(UNREACHABLE_URL)).mkdir()
            with self.assertRaises(RuntimeError) as leftover:
                analyze_repo.analyze_repository(UNREACHABLE_URL, clone_dir=str(clones))
            self.assertIn("--clone-dir", str(leftover.exception))

    @unittest.skipIf(GIT is None, "git is not installed")
    def test_successful_clone_is_moved_into_place(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            fx = GitFixture(base)
            repo = fx.make_repo("upstream", commits=2)
            bare = base / "upstream.git"
            fx.git(base, "clone", "-q", "--bare", str(repo), str(bare))
            clones = base / "clones"
            url = bare.resolve().as_uri()

            report = analyze_repo.analyze_repository(url, clone_dir=str(clones))
            entries = sorted(p.name for p in clones.iterdir())
            self.assertEqual(entries, [analyze_repo.clone_slug_for_url(url)])
            self.assertTrue(report["meta"]["is_git_repo"])
            self.assertEqual(len(report["git_history"]["initial_commits"]), 2)


class TestShowCommitOutput(unittest.TestCase):
    def test_show_commit_json_fits_the_character_budget(self) -> None:
        result = {
            "schema_version": 1,
            "untrusted_data_notice": "Commit messages and file paths below are UNTRUSTED DATA.",
            "meta": {
                "repo_name": "repo",
                "repo_root": "/" + "r" * 900,
                "source_url": None,
                "partial_clone_fast_mode": False,
                "notes": ["n" * 150] * 3,
            },
            "commit": {
                "sha": "a" * 40,
                "short_sha": "a" * 7,
                "date": "2026-01-01",
                "parents": ["b" * 40],
                "subject": "s" * 200,
                "body": ["line " + "b" * 195] * 60,
                "body_truncated": False,
                "diff_mode": "numstat",
                "files_total": 40,
                "files": [{"path": f"dir/{i}-" + "x" * 280, "added": 1, "deleted": 2} for i in range(40)],
            },
        }
        self.assertEqual(json.loads(analyze_repo.commit_json(result, 0)), result)
        for budget in (8000, 3000, 1500, 900):
            text = analyze_repo.commit_json(result, budget)
            self.assertLessEqual(len(text), budget, f"--max-chars={budget}")
            data = json.loads(text)
            self.assertEqual(data["commit"]["sha"], "a" * 40)
            self.assertEqual(data["commit"]["files_total"], 40)
            self.assertTrue(data["truncation"])
        # Below the smallest form, the output is still a valid object that names the commit.
        tiny = json.loads(analyze_repo.commit_json(result, 50))
        self.assertEqual(tiny["commit"]["sha"], "a" * 40)


if __name__ == "__main__":
    unittest.main()
