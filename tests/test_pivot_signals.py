"""Tests for Git history & --diff direction-shift (pivot) detection and map/HTML compatibility."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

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
class TestPivotSignals(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name)
        self.fx = GitFixture(self.base)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.fx.git(self.repo, "init", "-q")

        _write(
            self.repo,
            "package.json",
            json.dumps(
                {
                    "name": "demo-app",
                    "version": "0.1.0",
                    "dependencies": {
                        "express": "^4.18.0",
                        "better-sqlite3": "^9.0.0",
                    },
                },
                indent=2,
            )
            + "\n",
        )
        _write(
            self.repo,
            "docker-compose.yml",
            "services:\n  db:\n    image: mysql:8\n",
        )
        _write(
            self.repo,
            "prisma/schema.prisma",
            'datasource db {\n  provider = "sqlite"\n}\n',
        )
        _write(
            self.repo,
            "src/db/sqlite.ts",
            'export function connect() {\n  return process.env.SQLITE_PATH || "local.db";\n}\n',
        )
        _write(self.repo, ".env.example", "SQLITE_PATH=local.db\n")
        _write(self.repo, "README.md", "# Demo App\n")
        self.fx.git(self.repo, "add", "-A")
        self.fx.git(self.repo, "commit", "-q", "-m", "feat: initial sqlite backend")
        self.init_head = self.fx.head(self.repo)

        # Routine non-pivot commit (should NOT be flagged as a direction shift).
        _write(self.repo, "README.md", "# Demo App\n\nSmall typo fix.\n")
        self.fx.git(self.repo, "add", "README.md")
        self.fx.git(self.repo, "commit", "-q", "-m", "docs: fix typo in readme")
        self.pre_pivot_head = self.fx.head(self.repo)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _apply_postgres_pivot(self) -> None:
        _write(
            self.repo,
            "package.json",
            json.dumps(
                {
                    "name": "demo-app",
                    "version": "0.2.0",
                    "dependencies": {
                        "express": "^4.19.0",
                        "pg": "^8.11.0",
                    },
                },
                indent=2,
            )
            + "\n",
        )
        _write(
            self.repo,
            "docker-compose.yml",
            "services:\n  db:\n    image: postgres:16\n",
        )
        _write(
            self.repo,
            "prisma/schema.prisma",
            'datasource db {\n  provider = "postgresql"\n}\n',
        )
        (self.repo / "src/db/sqlite.ts").unlink()
        _write(
            self.repo,
            "src/db/postgres.ts",
            'export function connect() {\n  return process.env.DATABASE_URL;\n}\n',
        )
        _write(self.repo, ".env.example", "DATABASE_URL=postgres://localhost:5432/demo\n")
        _write(self.repo, ".env", "DATABASE_URL=postgres://admin:supersecretpw@prod/db\n")

    def test_history_detects_db_pivot_ignores_initial_and_routine_and_hides_secrets(self) -> None:
        self._apply_postgres_pivot()
        self.fx.git(self.repo, "add", "-A")
        self.fx.git(self.repo, "commit", "-q", "-m", "refactor: migrate storage from sqlite to postgres")

        report = analyze_repo.analyze_repository(str(self.repo))
        pivots = report["git_history"]["pivot_commits"]
        self.assertEqual(len(pivots), 1)
        p = pivots[0]
        self.assertIn("migrate storage from sqlite to postgres", p["subject"])
        self.assertIn("manifest_change", p["reasons"])
        self.assertIn("schema_migration", p["reasons"])
        self.assertIn("module_replacement", p["reasons"])
        self.assertIn("pivot_subject", p["reasons"])
        # Sensitive .env must never appear in sample_files even if tracked.
        self.assertFalse(any(".env" == item.split()[-1] for item in p["sample_files"]))

        md = analyze_repo.render_markdown(report, max_chars=0)
        self.assertIn("### Potential Direction Shifts / Pivots", md)
        self.assertIn("manifest_change", md)
        self.assertNotIn("supersecretpw", md)

    def test_diff_detects_dependency_image_env_schema_and_module_swaps(self) -> None:
        self._apply_postgres_pivot()
        self.fx.git(self.repo, "add", "package.json", "docker-compose.yml", "prisma/schema.prisma", "src/db/postgres.ts", ".env.example")
        self.fx.git(self.repo, "rm", "-q", "src/db/sqlite.ts")
        self.fx.git(self.repo, "commit", "-q", "-m", "refactor: switch db from sqlite to postgres")

        report = analyze_repo.analyze_diff(str(self.repo), f"{self.pre_pivot_head}..HEAD")
        ps = report["diff"]["pivot_signals"]

        dep_by_file = {d["file"]: d for d in ps["dependency_changes"]}
        self.assertIn("package.json", dep_by_file)
        self.assertIn("better-sqlite3", dep_by_file["package.json"]["removed"])
        self.assertIn("pg", dep_by_file["package.json"]["added"])
        # Version bump of express (^4.18.0 -> ^4.19.0) is NOT a dependency swap.
        self.assertNotIn("express", dep_by_file["package.json"]["removed"])
        self.assertNotIn("express", dep_by_file["package.json"]["added"])

        self.assertIn("docker-compose.yml", dep_by_file)
        self.assertIn("image:mysql:8", dep_by_file["docker-compose.yml"]["removed"])
        self.assertIn("image:postgres:16", dep_by_file["docker-compose.yml"]["added"])

        self.assertIsNotNone(ps["env_var_changes"])
        self.assertIn("SQLITE_PATH", ps["env_var_changes"]["removed"])
        self.assertIn("DATABASE_URL", ps["env_var_changes"]["added"])

        schema_paths = {sf["path"] for sf in ps["schema_files"]}
        self.assertIn("prisma/schema.prisma", schema_paths)

        self.assertIsNotNone(ps["replaced_files"])
        self.assertIn("src/db/sqlite.ts", ps["replaced_files"]["deleted"])
        self.assertIn("src/db/postgres.ts", ps["replaced_files"]["added"])

        self.assertEqual(len(ps["pivot_commits"]), 1)

        md = analyze_repo.render_diff_markdown(report, max_chars=0)
        self.assertIn("## Direction Shifts / Pivot Signals", md)
        self.assertIn("better-sqlite3", md)
        self.assertIn("image:postgres:16", md)
        self.assertIn("DATABASE_URL", md)
        self.assertNotIn("supersecretpw", md)

        # Tight JSON budget stays valid and within max_chars.
        compact = analyze_repo.diff_json(report, max_chars=450)
        self.assertLessEqual(len(compact), 450)
        self.assertIsInstance(json.loads(compact), dict)

    def test_routine_doc_diff_omits_pivot_section(self) -> None:
        report = analyze_repo.analyze_diff(str(self.repo), f"{self.init_head}..{self.pre_pivot_head}")
        self.assertFalse(analyze_repo._has_diff_pivot_signals(report["diff"]["pivot_signals"]))
        md = analyze_repo.render_diff_markdown(report, max_chars=0)
        self.assertNotIn("## Direction Shifts / Pivot Signals", md)

    def test_partial_clone_flag_skips_range_manifest_diffs_and_keeps_history_pivots_safe(self) -> None:
        self._apply_postgres_pivot()
        self.fx.git(self.repo, "add", "package.json", "prisma/schema.prisma", "src/db/postgres.ts")
        self.fx.git(self.repo, "rm", "-q", "src/db/sqlite.ts")
        self.fx.git(self.repo, "commit", "-q", "-m", "refactor: switch db to postgres")

        # Mark repo as a promisor partial clone with an unreachable remote URL.
        self.fx.git(self.repo, "config", "remote.origin.url", "https://127.0.0.1:1/unreachable.git")
        self.fx.git(self.repo, "config", "remote.origin.promisor", "true")
        self.fx.git(self.repo, "config", "remote.origin.partialclonefilter", "blob:none")

        hist = analyze_repo.extract_git_history(self.repo, True)
        self.assertTrue(hist["partial_clone_fast_mode"])
        self.assertEqual(len(hist["pivot_commits"]), 1)

        diff_rep = analyze_repo.analyze_diff(str(self.repo), f"{self.pre_pivot_head}..HEAD")
        self.assertTrue(diff_rep["meta"]["partial_clone_fast_mode"])
        # Manifest diffs are skipped on partial range diffs to prevent lazy blob fetches.
        self.assertEqual(diff_rep["diff"]["pivot_signals"]["dependency_changes"], [])
        # Tree/path-based signals still work safely.
        self.assertTrue(diff_rep["diff"]["pivot_signals"]["schema_files"])
        self.assertIsNotNone(diff_rep["diff"]["pivot_signals"]["replaced_files"])

    def test_map_with_defense_pivot_prompt_passes_verify_and_export_html(self) -> None:
        head = self.fx.head(self.repo)
        short = head[:7]
        _write(
            self.repo,
            ".giterview/map.md",
            f"""---
schema_version: 1
repo: demo-app
source_url: local
head_commit: {head}
analyzed_at: 2026-12-11T00:00:00Z
language: en
scope: full-repo
---

# Architecture Map: demo-app

## 1. System Overview & Boundaries
- **Purpose**: Demo app.

## 4. Architectural Decisions (D1–D1)

### D1. SQLite Storage
- **Problem**: Local persistence without external DB setup.
- **Constraints**: Fast local start.
- **Actual Design**: Connect via `src/db/sqlite.ts:L1-L3` (`connect`).
- **Alternatives & Tradeoffs**: Postgres adds operational overhead.
- **Evidence**: `src/db/sqlite.ts:L1-L3` (`connect`), commit `{short}`
- **Interview Progression Prompts**:
  - *Initial prompt*: How would you store local state?
  - *Defense / Pivot prompt*: Why did you choose SQLite in `src/db/sqlite.ts:L1-L3`?
  - *Constraint step 1*: What breaks under concurrent writes?
  - *Hint*: Think about file locking.
  - *Choices (A/B/C)*: A) Tradeoff defense B) Honest limitation + Postgres path C) MVP scope framing
""",
        )
        ver = analyze_repo.verify_map(str(self.repo))
        self.assertTrue(ver["verification"]["ok"], ver["verification"]["issues"])
        exp = analyze_repo.export_html(str(self.repo))
        self.assertTrue(exp["export"]["ok"])
        self.assertTrue((self.repo / ".giterview/tour.html").is_file())


if __name__ == "__main__":
    unittest.main()
