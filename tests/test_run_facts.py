"""Tests for JS/TS alias resolution, "How It Runs" facts, key symbols, and the module diagram."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import time
import unittest
from typing import Any, Dict, List, Set, Tuple
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "giterview" / "scripts"))

import analyze_repo  # noqa: E402


def _write(base: pathlib.Path, rel: str, content: str) -> pathlib.Path:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _edges(report: Dict[str, Any]) -> Set[Tuple[str, str]]:
    return {(e["from"], e["to"]) for e in report["import_graph"]["internal_edges"]}


class TestJsonc(unittest.TestCase):
    def test_comments_trailing_commas_and_strings(self) -> None:
        text = '﻿{\n  // line\n  "a": "http://x/*y*/", /* block */\n  "b": [1, 2,],\n}\n'
        self.assertEqual(analyze_repo.parse_jsonc(text), {"a": "http://x/*y*/", "b": [1, 2]})

    def test_hostile_input_stays_linear(self) -> None:
        crafted = "/*" * 50000 + '"' * 3 + "//" * 50000
        t0 = time.perf_counter()
        with self.assertRaises(ValueError):
            analyze_repo.parse_jsonc(crafted)
        self.assertLess(time.perf_counter() - t0, 1.0)


class TestJsResolution(unittest.TestCase):
    def test_tsconfig_paths_extends_workspaces_and_app_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "mono"
            _write(
                root,
                "tsconfig.base.json",
                '{ // base\n "compilerOptions": { "baseUrl": ".", "paths": {\n'
                '   "@acme/utils/*": ["packages/utils/src/*"],\n'
                '   "@acme/*": ["packages/wrong/*"],\n'
                '   "@shared": ["packages/shared/src/index.ts"],\n'
                '   "@evil/*": ["../outside/*"], } } }\n',
            )
            _write(root, "package.json", json.dumps({"name": "mono", "private": True}))
            _write(root, "apps/web/package.json", json.dumps({"name": "@acme/web", "dependencies": {"next": "14"}}))
            _write(
                root,
                "apps/web/tsconfig.json",
                '{ "extends": "../../tsconfig.base", "compilerOptions": { "baseUrl": ".", "paths": { "@/*": ["./src/*"] } } }',
            )
            _write(
                root,
                "apps/web/src/app/page.tsx",
                "import { Button } from '@acme/ui';\n"
                "import { Card } from '@acme/ui/card';\n"
                "import { cn } from '@/lib/cn';\n"
                "import x from '@evil/x';\n",
            )
            _write(root, "apps/web/src/lib/cn.ts", "export const cn = 1;\n")
            _write(root, "packages/ui/package.json", json.dumps({"name": "@acme/ui", "main": "dist/esm/index.js"}))
            _write(root, "packages/ui/src/index.ts", "export * from './button';\n")
            _write(root, "packages/ui/src/button.tsx", "import { fmt } from '@acme/utils/format';\nimport { s } from '@shared';\n")
            _write(root, "packages/ui/src/card.tsx", "export const Card = 1;\n")
            _write(root, "packages/utils/src/format.ts", "export const fmt = 1;\n")
            _write(root, "packages/shared/src/index.ts", "export const s = 1;\n")
            _write(root, "packages/wrong/utils/format.ts", "export const fmt = 2;\n")
            _write(pathlib.Path(tmp), "outside/x.ts", "export default 1;\n")
            # A second app without its own config still resolves "@/" inside itself.
            _write(root, "apps/admin/src/main.ts", "import { db } from '@/db';\n")
            _write(root, "apps/admin/src/db.ts", "export const db = 1;\n")

            report = analyze_repo.analyze_repository(str(root))
            edges = _edges(report)
            self.assertIn(("apps/web/src/app/page.tsx", "packages/ui/src/index.ts"), edges)
            self.assertIn(("apps/web/src/app/page.tsx", "packages/ui/src/card.tsx"), edges)
            self.assertIn(("apps/web/src/app/page.tsx", "apps/web/src/lib/cn.ts"), edges)
            # The longest matching prefix wins over "@acme/*" (TypeScript's rule).
            self.assertIn(("packages/ui/src/button.tsx", "packages/utils/src/format.ts"), edges)
            self.assertNotIn(("packages/ui/src/button.tsx", "packages/wrong/utils/format.ts"), edges)
            self.assertIn(("packages/ui/src/button.tsx", "packages/shared/src/index.ts"), edges)
            self.assertIn(("apps/admin/src/main.ts", "apps/admin/src/db.ts"), edges)
            self.assertFalse(any("outside" in b for _, b in edges))

            diagram = report["module_graph"]["mermaid"]
            self.assertTrue(diagram.startswith("flowchart LR"))
            self.assertIn('["apps/web"]', diagram)
            self.assertIn('["packages/ui"]', diagram)
            self.assertEqual(diagram, analyze_repo.analyze_repository(str(root))["module_graph"]["mermaid"])

    def test_nested_manifest_entrypoints_are_repository_relative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "nested"
            _write(root, "packages/cli/package.json", json.dumps({"name": "cli", "bin": {"cli": "./bin/run.js"}}))
            _write(root, "packages/cli/bin/run.js", "console.log(1);\n")
            report = analyze_repo.analyze_repository(str(root))
            self.assertIn("packages/cli/bin/run.js", [ep["path"] for ep in report["entrypoints"]])


class TestCommandRedaction(unittest.TestCase):
    def test_bare_and_prefixed_secret_names_are_masked(self) -> None:
        cases = {
            "TOKEN=abc123 node x.js": "TOKEN=*** node x.js",
            "API_KEY=hunter2 node x.js": "API_KEY=*** node x.js",
            "SECRET=s3cr3t ./run": "SECRET=*** ./run",
            "PASSWORD='pa ss' npm start": "PASSWORD=*** npm start",
            "export ACCESS_KEY=AKXX1234 && go run .": "export ACCESS_KEY=*** && go run .",
            "DB_PASSWORD=hunter2 node x.js": "DB_PASSWORD=*** node x.js",
            "CREDENTIALS=c1 ./x": "CREDENTIALS=*** ./x",
            "node x.js --token abc --api-key=def": "node x.js --token *** --api-key=***",
        }
        for raw, expected in cases.items():
            self.assertEqual(analyze_repo.redact_command(raw), expected)
        for plain in ("NODE_ENV=production next build", "PORT=3000 node server.js", "tsc -p tsconfig.json"):
            self.assertEqual(analyze_repo.redact_command(plain), plain)

    def test_unterminated_quotes_and_cut_words_do_not_leak(self) -> None:
        unterminated = analyze_repo.redact_command("PASSWORD='hunter two")
        self.assertNotIn("hunter", unterminated)
        self.assertNotIn("two", unterminated)
        straddling = analyze_repo.redact_command("echo hi TOKEN=" + "s3cr3t" * 100)
        self.assertNotIn("s3cr3t", straddling)
        self.assertTrue(straddling.startswith("echo hi"))

    def test_hostile_commands_stay_fast_and_bounded(self) -> None:
        for crafted in ("-" * 100000, "a-" * 50000, "a." * 50000 + "token=x", "--token " * 20000):
            t0 = time.perf_counter()
            out = analyze_repo.redact_command(crafted)
            self.assertLess(time.perf_counter() - t0, 1.0)
            self.assertLessEqual(len(out), analyze_repo.COMMAND_SCAN_CHARS + 4)


class TestHowItRuns(unittest.TestCase):
    def _project(self, root: pathlib.Path) -> None:
        _write(
            root,
            "package.json",
            json.dumps(
                {
                    "name": "shop",
                    "scripts": {
                        "dev": "next dev",
                        "deploy": "API_KEY=sk-live1234567890abcdef node deploy.js --token=ghp_abcdefghijklmnopqrstuvwxyz0123",
                        "sync": "curl https://user:pw@example.com/hook?sig=abc",
                    },
                    "dependencies": {"next": "14.0.0"},
                }
            ),
        )
        _write(root, "yarn.lock", "# lock\n")
        _write(root, "app/page.tsx", "export default function Home() { return null; }\n")
        _write(root, "app/(shop)/cart/[id]/page.tsx", "export default function Cart() { return null; }\n")
        _write(root, "app/api/orders/route.ts", "export async function GET() { return process.env.STRIPE_KEY; }\n")
        _write(root, "pages/_app.tsx", "export default function App() { return null; }\n")
        _write(root, "pages/api/legacy.ts", "export default function h() {}\n")
        _write(
            root,
            "server/index.js",
            "const app = require('express')();\n"
            "const adminRouter = require('express').Router();\n"
            "adminRouter.delete('/users/:id', h);\n"
            "app.get('/health', h);\n"
            "axios.get('/not-a-route');\n"
            "const p = process.env.PORT, h2 = process.env['SESSION_SECRET'], home = process.env.HOME;\n",
        )
        _write(
            root,
            "api/main.py",
            "import os\nfrom fastapi import FastAPI\napp = FastAPI()\n\n\n"
            "@app.get('/items/{item_id}')\ndef read_item(item_id: int):\n    return os.getenv('REDIS_URL')\n\n\n"
            "@bp.route('/legacy')\ndef legacy():\n    return os.environ['LEGACY_TOKEN']\n",
        )
        _write(root, "shop/urls.py", "from django.urls import path\nurlpatterns = [path('orders/<int:pk>/', view), path('', home)]\n")
        _write(
            root,
            "go/main.go",
            'package main\n\nimport "net/http"\n\nfunc main() {\n\thttp.HandleFunc("GET /orders/{id}", h)\n'
            '\tr.POST("/payments", h)\n\t_ = os.Getenv("GO_DSN")\n}\n',
        )
        _write(
            root,
            "java/src/main/java/shop/OrderController.java",
            '@RestController\n@RequestMapping("/api/v1")\npublic class OrderController {\n'
            '  @GetMapping("/orders")\n  public List<Order> all() { return null; }\n'
            '  @PostMapping(value = "/orders")\n  public Order add() { return System.getenv("JAVA_KEY"); }\n}\n',
        )
        _write(
            root,
            "nest/cats.controller.ts",
            "@Controller('cats')\nexport class CatsController {\n  @Get(':id')\n  one() {}\n  @Post()\n  add() {}\n}\n",
        )
        _write(root, ".env.example", "STRIPE_KEY=sk_test_placeholder_value\nNEXT_PUBLIC_URL=https://example.com\n")
        _write(root, ".env", "STRIPE_KEY=sk_live_real_secret_value_123\n")
        _write(root, "deploy/id_rsa", "-----BEGIN OPENSSH PRIVATE KEY-----\n")
        _write(root, "Makefile", "CC := gcc\nVERSION ?= 1\n.PHONY: dev\n\ndev: deps\n\t@yarn dev\n\n%.o: %.c\n\t$(CC) $<\n")
        _write(root, "Procfile", "web: yarn start\n")
        _write(root, "Dockerfile", "FROM node:20\nENV DB_PASSWORD=hunter2\nEXPOSE 3000\nCMD [\"yarn\", \"start\"]\n")
        _write(
            root,
            "compose.yaml",
            "services:\n  web:\n    build: .\n    ports:\n      - \"3000:3000\"\n    environment:\n"
            "      - DATABASE_URL=postgres://u:supersecret@db/app\n  db:\n    image: postgres:16\n",
        )

    def test_commands_env_routes_and_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "shop"
            self._project(root)
            reads: List[str] = []
            real_read = analyze_repo.read_text_safely

            def spy(path: Any, *args: Any, **kwargs: Any) -> Any:
                reads.append(pathlib.Path(path).name)
                return real_read(path, *args, **kwargs)

            with mock.patch.object(analyze_repo, "read_text_safely", side_effect=spy):
                report = analyze_repo.analyze_repository(str(root))
            self.assertIn("package.json", reads)
            self.assertEqual([name for name in reads if analyze_repo.is_sensitive_file_name(name)], [])
            run = report["how_it_runs"]
            dump = json.dumps(report, ensure_ascii=False) + analyze_repo.render_markdown(report, max_chars=0)

            # Secret values never reach the output, from any source.
            for secret in (
                "sk-live1234567890abcdef",
                "ghp_abcdefghijklmnopqrstuvwxyz0123",
                "user:pw@",
                "sig=abc",
                "sk_live_real_secret_value_123",
                "sk_test_placeholder_value",
                "hunter2",
                "supersecret",
            ):
                self.assertNotIn(secret, dump)

            self.assertEqual(run["package_manager"], {"name": "yarn", "evidence": "yarn.lock"})
            commands = {(c["source"], c["kind"], c["name"]): c["command"] for c in run["commands"]}
            self.assertEqual(commands[("package.json", "npm script", "dev")], "next dev")
            self.assertIn("API_KEY=*** node deploy.js --token=***", commands[("package.json", "npm script", "deploy")])
            self.assertEqual(commands[("Makefile", "make target", "dev")], "yarn dev")
            self.assertEqual({name for (src, kind, name) in commands if kind == "make target"}, {"dev"})
            self.assertEqual(commands[("Procfile", "process", "web")], "yarn start")
            self.assertEqual(commands[("Dockerfile", "docker EXPOSE", "")], "3000")
            self.assertIn(("Dockerfile", "docker CMD", ""), commands)
            self.assertEqual(commands[("compose.yaml", "compose service", "web")], "build .; port 3000:3000")
            self.assertEqual(commands[("compose.yaml", "compose service", "db")], "image postgres:16")

            env = {e["name"]: e for e in run["env_vars"]}
            self.assertEqual(env["STRIPE_KEY"]["file"], "app/api/orders/route.ts")
            self.assertEqual(env["STRIPE_KEY"]["template"], ".env.example")
            self.assertEqual(env["NEXT_PUBLIC_URL"]["files"], 0)
            for name in ("PORT", "SESSION_SECRET", "REDIS_URL", "LEGACY_TOKEN", "GO_DSN", "JAVA_KEY"):
                self.assertIn(name, env)
            self.assertNotIn("HOME", env)
            self.assertEqual(set(report["sensitive_files"]["paths"]), {".env", "deploy/id_rsa"})
            self.assertEqual(report["sensitive_files"]["total"], 2)

            routes = {(r["method"], r["path"]) for r in run["routes"]}
            expected = {
                ("PAGE", "/"),
                ("PAGE", "/cart/[id]"),
                ("API", "/api/orders"),
                ("API", "/api/legacy"),
                ("DELETE", "/users/:id"),
                ("GET", "/health"),
                ("GET", "/items/{item_id}"),
                ("ANY", "/legacy"),
                ("ANY", "/orders/<int:pk>"),
                ("ANY", "/"),
                ("GET", "/orders/{id}"),
                ("POST", "/payments"),
                ("GET", "/api/v1/orders"),
                ("POST", "/api/v1/orders"),
                ("GET", "/cats/:id"),
                ("POST", "/cats"),
            }
            self.assertEqual(expected - routes, set())
            self.assertNotIn(("GET", "/not-a-route"), routes)
            self.assertFalse([r for r in run["routes"] if r["file"] == "pages/_app.tsx"])

            md = analyze_repo.render_markdown(report, max_chars=0)
            self.assertIn("## How It Runs", md)
            self.assertIn("never execute them", md)
            self.assertIn("## Sensitive Files", md)

    def test_next_routes_need_a_next_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "plain"
            _write(root, "package.json", json.dumps({"name": "plain", "dependencies": {"vue": "3"}}))
            _write(root, "pages/index.ts", "export const x = 1;\n")
            report = analyze_repo.analyze_repository(str(root))
            self.assertEqual(report["how_it_runs"]["routes"], [])

    def test_python_router_prefixes_and_fullstack_subproject_graph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "fullstack"
            _write(root, "backend/app/__init__.py", "")
            _write(root, "backend/app/models.py", "class Item:\n    pass\n")
            _write(root, "backend/app/api/__init__.py", "")
            _write(root, "backend/app/api/routes/__init__.py", "")
            _write(root, "backend/app/api/routes/utils.py", "def unrelated():\n    pass\n")
            _write(
                root,
                "backend/app/api/routes/items.py",
                "from fastapi import APIRouter, FastAPI\n"
                "from app.models import Item\n"
                "import utils\n\n"
                'app = FastAPI()\n'
                'router = APIRouter(prefix="/items", tags=["items"])\n'
                'bp = Blueprint("legacy", __name__, url_prefix="/legacy")\n\n'
                '@router.get("/")\ndef list_items():\n    return []\n\n'
                '@router.post("/{id}")\ndef update_item(id: int):\n    return id\n\n'
                '@bp.route("/ping")\ndef ping():\n    return "ok"\n\n'
                '@app.get("/health")\ndef health():\n    return "ok"\n',
            )
            _write(root, "frontend/src/lib/api.ts", "export const fetchItems = () => [];\n")
            _write(
                root,
                "frontend/src/components/ItemList.tsx",
                "import { fetchItems } from '../lib/api';\nexport const ItemList = () => fetchItems();\n",
            )
            report = analyze_repo.analyze_repository(str(root))
            edges = _edges(report)
            self.assertIn(("backend/app/api/routes/items.py", "backend/app/models.py"), edges)
            # `import utils` inside a package must not falsely resolve to a sibling routes/utils.py.
            self.assertNotIn(("backend/app/api/routes/items.py", "backend/app/api/routes/utils.py"), edges)
            self.assertIn(("frontend/src/components/ItemList.tsx", "frontend/src/lib/api.ts"), edges)

            routes = {(r["method"], r["path"]) for r in report["how_it_runs"]["routes"]}
            self.assertIn(("GET", "/items"), routes)
            self.assertIn(("POST", "/items/{id}"), routes)
            self.assertIn(("ANY", "/legacy/ping"), routes)
            self.assertIn(("GET", "/health"), routes)
            self.assertNotIn(("GET", "/"), routes)

            diagram = report["module_graph"]["mermaid"] or ""
            self.assertTrue(diagram.startswith("flowchart LR"))
            self.assertIn('["frontend/src/components"]', diagram)
            self.assertIn('["frontend/src/lib"]', diagram)
            self.assertIn('["backend/app/api"]', diagram)
            self.assertIn('["backend/app"]', diagram)


class TestKeySymbolsAndDiagram(unittest.TestCase):
    def test_key_symbols_are_citable_and_prefer_large_public_definitions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "syms"
            helpers = "".join(f"def _h{i}():\n    return {i}\n\n\n" for i in range(20))
            body = "\n".join(f"    step_{i} = {i}" for i in range(40))
            _write(root, "app/main.py", helpers + f"def run_pipeline():\n{body}\n    return 0\n\n\nif __name__ == '__main__':\n    run_pipeline()\n")
            _write(root, "web/server.ts", "import { x } from './util';\nexport async function start() {}\nexport class Server {}\nexport const PORT = 1;\n")
            _write(root, "web/util.ts", "export const x = 1;\n")
            _write(root, "svc/main.go", "package main\n\nfunc main() {}\n\nfunc (s *Srv) Handle(w int) {}\n\ntype Srv struct{}\n")
            report = analyze_repo.analyze_repository(str(root))
            by_file = {f["file"]: f for f in report["key_symbols"]}

            main_syms = {s["name"]: s for s in by_file["app/main.py"]["symbols"]}
            self.assertIn("run_pipeline", main_syms)
            self.assertEqual(by_file["app/main.py"]["total"], 21)

            # Every reported symbol cites a real line range: the map verifier accepts all of them.
            citations = []
            for f in report["key_symbols"]:
                for s in f["symbols"]:
                    span = f"L{s['line']}-L{s['end_line']}" if s.get("end_line") else f"L{s['line']}"
                    citations.append(f"- `{f['file']}:{span}` (`{s['name']}`)")
            text = "---\nhead_commit: non-git\n---\n### D1. Symbols\n" + "\n".join(citations) + "\n"
            result = analyze_repo.verify_map_text(root, text, False, None)
            self.assertTrue(result["ok"], result["issues"])
            self.assertEqual([i for i in result["issues"] if "outside the cited lines" in i["problem"]], [])
            self.assertGreaterEqual(result["checked"]["symbols"], 8)

    def test_module_diagram_labels_cannot_break_mermaid(self) -> None:
        edges = [
            ('src/a"b]/x.py', "src/core/y.py"),
            ("src/core/y.py", "lib/z.py"),
            ("src/core/y.py", "lib/w.py"),
        ]
        graph = analyze_repo.build_module_graph(edges)
        mermaid = graph["mermaid"]
        self.assertTrue(mermaid.startswith("flowchart LR"))
        self.assertNotIn('a"b', mermaid)
        self.assertNotIn("]/", mermaid.replace('"]', ""))
        self.assertIn("-->|2|", mermaid)
        many = [(f"pkg{i}/a.py", f"pkg{i + 1}/b.py") for i in range(40)]
        wide = analyze_repo.build_module_graph(many, max_nodes=14)
        self.assertLessEqual(len(wide["nodes"]), 14)
        self.assertEqual(wide["total_module_edges"], 40)


class TestOutputBudget(unittest.TestCase):
    def test_json_output_fits_budget_or_degrades_to_minimal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "budget"
            TestHowItRuns()._project(root)
            report = analyze_repo.analyze_repository(str(root))
            for budget in (8000, 4000, 2500):
                text = analyze_repo.enforce_json_max_chars(report, budget)
                self.assertLessEqual(len(text), budget)
                self.assertIn("untrusted_data_notice", json.loads(text))
            tiny = json.loads(analyze_repo.enforce_json_max_chars(report, 50))
            self.assertIn("raise --max-chars", tiny["truncation"][-1])
            md = analyze_repo.render_markdown(report, max_chars=0)
            self.assertEqual(sum(1 for line in md.splitlines() if line.lstrip().startswith("```")) % 2, 0)


if __name__ == "__main__":
    unittest.main()
