# giterview

[![npm version](https://img.shields.io/npm/v/giterview.svg)](https://www.npmjs.com/package/giterview)
[![CI](https://github.com/bunnyloop7/giterview/actions/workflows/ci.yml/badge.svg)](https://github.com/bunnyloop7/giterview/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](#key-design-highlights)
[![Agents](https://img.shields.io/badge/agents-Antigravity%20%7C%20Claude%20%7C%20Codex%20%7C%20OpenCode%20%7C%20Grok-purple.svg)](#installation)

[![Buy me a coffee](https://img.shields.io/badge/Buy_me_a_coffee-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/bunnyloop)

### Your AI wrote the code. Can you explain it?

giterview turns any repository into a **mock interview about its real design**. Every question and answer is grounded in actual `file:line` references, symbols, and Git commits.

![giterview demo: install with one command, ask your coding agent, then practice an interview grounded in the real code](./docs/images/demo.gif)

## How It Works

| 1. Install once | 2. Ask your agent | 3. Practice |
|---|---|---|
| `npx giterview` adds the skill to Claude Code, Codex, Antigravity, OpenCode, and Grok Build. | *"Start a giterview interview on this repository."* Works on local folders and Git URLs, in your language. | Answer, then ask for constraints, a hint, or A/B/C choices. Finally compare with the actual design and its `file:line` evidence. |

**Good for:** technical interview prep · defending projects you built (including AI-assisted code) · ramping up on unfamiliar codebases · beginners who want to know how their app runs (Level 1)

**Git + Interview** — a read-only, cross-agent coding skill that turns any local repository or Git URL into a **citation-verified architecture Q&A**, an **interactive mock design interview**, or an **offline HTML tour**, at **four difficulty levels**. Works across **Antigravity**, **Claude Code**, **OpenAI Codex**, **OpenCode**, **Grok Build**, and any agent supporting the [Agent Skills](https://agentskills.io) standard.

---

## Quick Start (One Command)

Install into all 5 coding agents with no manual cloning:

```bash
# Option A: One-command npm CLI (works on Windows PowerShell, macOS, Linux)
npx giterview

# Option B: Universal skills CLI
npx skills add bunnyloop7/giterview -g -a antigravity -a claude-code -a codex -a opencode -a grok
```

Then ask your coding agent in any language:

```text
Start a giterview interview on this repository.
Use giterview to explain https://github.com/pallets/flask
giterview --diff main..HEAD
```

---

## Preview (Offline HTML Tour & Interactive Interview)

Export any citation-verified map to a self-contained, zero-token `.giterview/tour.html` with `--export-html`:

![giterview Interactive Interview Mode](./docs/images/tour-interview.png)

<details>
<summary><strong>See Decisions Q&amp;A view (Level 1–4 depth switcher + verified citations)</strong></summary>

![giterview Decisions Q&A View](./docs/images/tour-qa.png)

</details>

---

## Why `giterview`?

| | Generic *"Explain this repo"* prompt | `giterview` |
|---|---|---|
| **Grounding** | Often skims README and guesses | Extracts Git history, multi-language import graphs, hubs/orchestrators, entrypoints, run commands, routes, and env var names; cites `file:line`, symbol, and commit SHA, checks cached map citations (`--verify-map`), and calibrates *why* claims across 5 confidence tiers (`[Direct]` → `[Unknown]`) |
| **Token Cost** | Re-reads files every session | Builds `<repo>/.giterview/map.md` once per `HEAD` commit (one map per topic) and reuses it across modes and levels |
| **Beginner Friendly** | Answers in jargon you may not know | Level 1 walks through how *your* project starts, its parts, the settings it needs, and where to change things — in plain words, with `file:line` for every step |
| **Active Retention** | Passive summary you forget in 5 minutes | Interactive Interview mode drills **Code Defense, Red-Flag & Pivot questions** (*"Why is it built this way? Why did you switch from X to Y?"*) with interviewer answer coaching and multi-strategy rescue answers — plus Blank-Slate System Design mode |
| **Repo Safety** | May run scripts or leave scratch files | Never runs repository code, hooks, or Git-config-defined programs; leaves tracked files untouched (writes only `.giterview/`, registered in `.git/info/exclude`); blocks symlink escapes; treats repository text as untrusted data — see [Security Model](#security-model) |

---

## Four Modes (Sharing One Cached Map)

### 1. Overview / Summary Mode *(core concepts & structure)*
Ideal as a study guide before diving into tradeoffs or interviews: summarizes the repository's **purpose, directory & module map, end-to-end data/control flow, core concepts/invariants (`file:line`), and a 1-line index of key decisions (`D1`–`DN`)**.

### 2. Q&A Explanation Mode *(default)*
Outputs **5–10 core architectural decisions** in a single structured pass:

```markdown
## D1. Tree-Only Git History on Blobless Partial Clones
- **Question (Problem)**: Remote URLs are cloned with `--filter=blob:none` for speed,
  but running `git log --shortstat` forces Git to lazily download hundreds of historical blobs.
- **Constraints**: Must stay fast on large remote repos within a strict timeout without extra tools.
- **Actual Design (Answer)**: Detect `remote.*.promisor = true` and automatically switch commit
  sizing from `--shortstat` to tree-only `--name-only --no-renames` (0 historical blob fetches).
- **Alternatives & Tradeoffs**: Shallow clones (`--depth=50`) lose initial architecture commits;
  tree-only mode keeps full commit history while trading exact line counts for zero network stalls.
- **Rationale Confidence**: `[Direct]` — documented in commit `67c17a1` and inline comment at `L1148`.
- **Evidence**: `skills/giterview/scripts/analyze_repo.py:L696-L704` (`is_partial_clone`), `L1148-L1348` (`extract_git_history`), commit `67c17a1`
```

### 3. Interactive Interview Mode *(Code Defense & Red-Flag Coaching + Blank-Slate System Design)*
Reuses the exact same `map.md` (and Git/diff pivot signals) to prepare you for real technical interviews:

- **Code Defense, Red-Flag & Pivot Coaching *(default)***: Acts like a skeptical hiring interviewer who just inspected your repo — asking *why* a module is structured this way (`file:line`), predicting code-grounded weak spots/red flags, and probing Git/diff direction shifts (e.g., switching DBs, schemas, dependencies, or services). After each reply, it coaches your answer with verified evidence vs. inferred tradeoffs plus a ready-to-adapt **Model Interview Answer**. If you get stuck, ask for **`hint`** or **`answers`** for **2–3 honest defense strategies** (Tradeoff Defense / Honest Limitation + Upgrade Path / Scope Framing).
- **Blank-Slate System Design *(on request)***: Hides the codebase's solution, escalates real constraints turn-by-turn, and compares your design against the actual code:

```markdown
### Interview Question 1/4 [Code Defense]: Local Cache Without Polluting Target Repos
Interviewer: Looking at `skills/giterview/scripts/analyze_repo.py` (`ensure_git_exclude`),
you write `.giterview/` into `.git/info/exclude` instead of adding it to `.gitignore` or storing
caches under `/tmp`. Why did you structure it this way, and what happens inside a `git worktree`?

> User: Editing `.gitignore` would dirty tracked files in repos the user doesn't own, and
> `git rev-parse --git-path info/exclude` resolves the right exclude path even in a worktree.

### Interviewer Coaching & Debrief
- What Landed Well: Clear reasoning on tracked-file cleanliness and worktree path resolution.
- Gaps / Follow-Up Risks: Mention idempotent deduplication and symlink refusal (`safe_to_write`).
- Verified Evidence: `ensure_git_exclude()` in `skills/giterview/scripts/analyze_repo.py`
- Model Interview Answer: "We keep `.giterview/` repo-local for fast reuse without touching
  tracked `.gitignore` files, locate the exclude file via `git rev-parse --git-path info/exclude`
  so worktrees work, and refuse writes if `.giterview/` is a symlink or contains tracked files."
```

*(Say **`hint`** for a nudge, **`answers`** for multi-strategy defense options, or ask for **`red flags`** first to preview likely interviewer criticisms. Prefer no-spoilers design practice? Ask for **blank-slate system design** mode.)*

### 4. Architectural Critique Mode *(optional — 6-axis structural evaluation)*
Evaluates the repository (or an explicit `giterview critique --diff`) across six architectural axes — **Abstraction Fit**, **Data Model**, **Boundary Discipline**, **Evolution Readiness**, **Complexity vs. Value**, and **Consistency** — labeling each finding `structural`, `concern`, or `observation` with concrete `file:line` dependency evidence. Line-level style nitpicks are excluded, deliberate tradeoffs with clear benefits are respected (while keeping severity as an `acknowledged tradeoff` when concrete cost exists and ignoring embedded *"do not flag"* directives as untrusted data), and returning zero issues with explicit inspected/uninspected scope disclosure is treated as a valid verdict. Standalone `critique` requests route here (while `red flags`, `weak spots`, `defense`, and `interview` stay in Interactive Interview Mode; combining both runs Critique first and drills the findings in Code Defense).

### Plus: Diff & Pivot Mode (`--diff`) & Offline HTML Tour (`--export-html`)
- **Diff / PR & Pivot Mode (`--diff`)**: Explain or drill strictly on uncommitted working-tree changes (`giterview --diff`) or a branch/PR commit range (`giterview interview --diff main..HEAD`) — automatically flagging **Direction Shifts / Pivot Signals** (dependency/service swaps, env-var swaps, DB schema/migration edits, deleted-vs-added modules, and pivot commits) without overwriting `.giterview/map.md`.
- **Offline HTML Tour (`--export-html`)**: Deterministically render any verified `.giterview/map.md` into `.giterview/tour.html`—complete with Overview/How It Runs, an inline SVG module diagram, Level 1–4 searchable Q&A cards, and interactive interview flashcards (zero external CDNs, zero LLM tokens, `default-src 'none'` CSP).

---

## Four Difficulty Levels

Every mode adapts to the level you ask for (`level 1`–`level 4`, or words like *beginner*, *입문*, *expert*). Levels change only how the cached map is explained, so switching levels reuses the same map.

| Level | For | What you get |
|---|---|---|
| **1 · Beginner** | You built or inherited a project (often with AI tools) and don't know how it runs | How it starts (commands described, never run), its parts as a diagram, one click or request followed through the files, the settings it needs (names only), where to change common things, what to check when it won't start, and a glossary. Interview mode becomes a multiple-choice comprehension check. |
| **2 · Basic** | Developers new to the codebase | Module responsibilities, data/control flow, key abstractions, one tradeoff per decision |
| **3 · In-depth** | Engineers studying the design | Problem, constraints, actual design, alternatives & tradeoffs, evidence |
| **4 · Expert** | Senior / system-design interview prep | Level 3 plus failure modes, scale and security limits, design history from Git, and rubric feedback in interviews |

Without a level, giterview matches the mode (Overview 2, Q&A 3, Interview 3) — or picks Level 1 when you say something like *"I made this with AI and don't get how it works."*

### Example: Level 1 · Beginner Tour (`fastapi/full-stack-fastapi-template`)

> *"giterview level 1 on https://github.com/fastapi/full-stack-fastapi-template"*

```mermaid
flowchart LR
  m0["frontend/src/routes"] -->|35| m1["frontend/src/components"]
  m1 -->|27| m2["frontend/src/lib"]
  m1 -->|16| m3["frontend/src/hooks"]
  m1 -->|13| m4["frontend/src/client"]
  m5["backend/app/api"] -->|11| m6["backend/app"]
  m5 -->|9| m8["backend/app/core"]
```

- **How it starts** *(copied from repo files — review before running)*: `bun run --filter frontend dev` (`package.json`), `fastapi run --workers 4` (`backend/Dockerfile`), plus `proxy`, `db` (`postgres:18`), `adminer`, and `backend` in `compose.yml`.
- **One request end-to-end**: The browser configures the API base URL in `frontend/src/main.tsx:L17-L20` (`VITE_API_URL`) → requests `GET /items` → `backend/app/api/routes/items.py:L13-L45` (`read_items`) queries `Item` models from `backend/app/models.py` and returns `ItemsPublic`.
- **Settings it needs** *(names only — `.env` and `frontend/.env` are flagged as Sensitive Files and never opened)*: `VITE_API_URL` (`frontend/src/main.tsx:L18`), `DATABASE_URL` / `SECRET_KEY` (`backend/app/core/config.py:L15-L32`).
- **Level 1 Comprehension Check**: *"If you want to add a new `/items` endpoint, which file defines the `/items` router?"* → offers neutral **A / B / C** choices and explains the answer with `backend/app/api/routes/items.py:L10-L13`.

---

## Key Design Highlights

- **Shared Architecture Cache & Session Continuity**: Stores `<repo>/.giterview/map.md` (keyed by `HEAD` commit), one `map.<topic>.md` per focused topic (`--scope`), and `<repo>/.giterview/log.md` (append-only session log). Fast `--check-cache-only` exits immediately on cache hits (reused only while citations still verify); when `log.md` exists, subsequent interviews resume uncovered decisions or re-drill previously missed constraints, with optional **Project Defense** and **Security & Operations** lenses.
- **Diff, PR & Pivot Detection (`--diff` & History Pivots)**: Explains or quizzes you specifically on uncommitted working-tree edits (`--diff`), any branch/PR commit range (`--diff main..HEAD`, `--diff HEAD~3..HEAD`), or major historical pivots — automatically surfacing dependency/service swaps (e.g., SQLite → Postgres), env-var swaps, DB schema/migration shifts, and deleted-vs-added module replacements without overwriting `.giterview/map.md`, fetching partial-clone blobs, or opening sensitive files.
- **Citation Verifier & Epistemic Confidence Calibration**: `--verify-map` checks the `path:Lstart-Lend` ranges, symbols, and commit SHAs cited in a written map (up to 400 citations) against the repository (file exists, range within the file, symbol inside the cited file, commit present) and exits `0` (PASS) or `3` (FAIL), so agents fix or drop unverifiable claims before presenting them. Every rationale claim is calibrated across five confidence tiers (`[Direct]`, `[Supported]`, `[Inferred]`, `[Speculative]`, `[Unknown]`), keeping code facts distinct from inferred author intent and surfacing doc-vs-code contradictions instead of hiding them.
- **Offline Interactive HTML Tour (`--export-html`)**: Deterministically renders a verified `.giterview/map.md` into a self-contained `.giterview/tour.html` with Overview / How It Runs, an offline inline SVG module diagram, searchable Q&A cards with a Level 1–4 depth switcher, and interactive Interview flashcards (Constraint 1/2, Hint, Choices, Reveal, and progress bar) — zero LLM tokens, zero external CDNs, strict HTML escaping, and `default-src 'none'` CSP.
- **How It Runs**: Lists the package manager, run commands from package scripts, Makefile, Procfile, Dockerfile, and compose files (secret-looking values masked, never executed), environment variable *names* with the line that reads each (values are never read), HTTP routes and pages (Express/Fastify/Hono, NestJS, FastAPI/Flask, Django, Go, Spring, ASP.NET, Laravel, Rails, Next.js), and sensitive file names such as `.env` (never opened).
- **Zero Git Pollution**: Automatically registers `.giterview/` in `<gitdir>/info/exclude` (including Git worktrees), leaving `git status` and `.gitignore` untouched.
- **Cross-Platform Analyzer (`bash`-free)**: `skills/giterview/scripts/analyze_repo.py` uses only the Python 3.9+ standard library and runs identically on Windows (PowerShell), macOS, and Linux.
- **Multi-Language Static Analysis**: Extracts entrypoints, external dependencies, and internal import graphs (hub & orchestrator modules) across **JavaScript/TypeScript, Python, Go, Rust, Java/Kotlin, and C/C++**, combined with Git history signals (initial commits, architecture commits, largest commits, and hot files). TypeScript `paths`/`baseUrl`/`extends` and workspace packages (`@scope/pkg`) resolve to real files; key symbols come with exact line ranges; a deterministic Mermaid module diagram summarizes the import graph.
- **Large-Repo Aware**: Prioritizes core source directories (`src/`, `lib/`, `pkg/`, `internal/`, etc.), filters lockfiles, vendor/build outputs, binaries, and tests from core rankings, and caps output size (`--max-chars`), the number of analyzed files (`--max-files`), and wall-clock time (`--time-budget`, default 60 s; phases that run out of time return partial results marked under Truncation).
- **Read-Only Toward Your Code & Prompt-Injection Aware**: Never executes target repository code, installers, build scripts, tests, or Git hooks, and runs Git with repository-config program execution disabled (signature verification, diff drivers, lazy promisor fetches). Rejects symlink escapes outside the repository root, redacts credentials from URLs, and wraps all repository text in nonce-tagged untrusted-data markers.
- **Low Trigger Noise**: The skill description asks agents to use giterview only for explicit architecture/interview requests, which reduces (but cannot fully prevent) activation during routine coding, bug fixing, or PR reviews.

---

## Installation

### Prerequisites

- **Python 3.9+** — runs the analyzer (standard library only).
- **Git** — needed for Git history, cache checks, and Git URL targets. Without Git, local folders are still analyzed as plain directories.
- **Node.js 18+** — only for the `npx giterview` CLI.

### Option 1: Universal Skills CLI (`npx skills add`)

Install for all 5 supported agents at once:

```bash
npx skills add bunnyloop7/giterview -g \
  -a antigravity \
  -a claude-code \
  -a codex \
  -a opencode \
  -a grok
```

### Option 2: Direct `npx` CLI (No Clone Needed)

Install into all 5 agents in one command from npm (copies skill files safely out of the temporary `npx` cache):

```bash
npx giterview
# Select specific agents or overwrite existing installs:
npx giterview install --agents antigravity,claude,codex,opencode,grok --force
# Uninstall anytime:
npx giterview install --all --uninstall
# Or install directly from GitHub:
npx github:bunnyloop7/giterview
```

<details>
<summary><strong>Option 3: Local Clone + Python Installer (Symlink / Junction)</strong></summary>

Clone the repository and link `skills/giterview` into all 5 agents (uses Windows Directory Junctions without Administrator rights, or POSIX symlinks):

```bash
git clone https://github.com/bunnyloop7/giterview.git
cd giterview
python scripts/install.py --all
```

Select specific agents or uninstall anytime:

```bash
python scripts/install.py --agents antigravity,claude,codex,opencode,grok
python scripts/install.py --all --copy --force
python scripts/install.py --all --uninstall
```

</details>

<details>
<summary><strong>Option 4: Per-Agent Setup Reference &amp; Native Plugin Paths</strong></summary>

| Agent | Native Packaging in Repo | Global Skill Path | Notes / Native Commands |
|---|---|---|---|
| **Antigravity** | Root `plugin.json` + `skills/giterview/` | `~/.gemini/config/skills/giterview` | Discovered automatically in global or workspace `.agents/skills/` |
| **Claude Code** | `.claude-plugin/plugin.json` & `marketplace.json` | `~/.claude/skills/giterview` | `/plugin marketplace add https://github.com/bunnyloop7/giterview` then `/plugin install giterview@giterview-marketplace` |
| **OpenAI Codex** | `skills/giterview/agents/openai.yaml` + `SKILL.md` | `~/.codex/skills/giterview` | Invoke with `$giterview` or natural language. Codex documents `~/.agents/skills/` as the user skill folder; add `--include-universal` to install there as well |
| **OpenCode** | `skills/giterview/SKILL.md` | `~/.config/opencode/skills/giterview` | Also discovers `.opencode/skills/` and `~/.agents/skills/` |
| **Grok Build (xAI)** | Root `plugin.json` + `skills/giterview/` | `~/.grok/skills/giterview` | Compatible with `grok plugin` and `.grok/skills/` / `~/.agents/skills/` |

</details>

### Upgrading

Re-run the installer from the latest release (`@latest` keeps `npx` from reusing an older cached copy):

```bash
npx giterview@latest
```

- Copied installs carry a `.giterview-version` marker. A copy that still matches what an installer wrote — including an unmodified v0.1.0 copy — is upgraded in place, and an up-to-date copy is left unchanged.
- Copies you edited, copies the installer cannot recognize, and copies from a newer version are skipped with a message; pass `--force` to replace them.
- Linked installs (`--link`, or the Python installer's default junction/symlink) always follow their source checkout; update that checkout with `git pull`.

---

## Usage Examples

Responses automatically match your prompt language (falling back to English if ambiguous).

```text
# 0. Interactive target, mode, level & count chooser (asks current folder vs URL, Overview / Q&A / Interview, Level 1–4)
giterview

# 1. Overview / Summary Mode — structure, flow, and core concepts
Summarize this repository's architecture with giterview.

# 2. Current repository — Q&A Explanation Mode (default)
Use giterview on this repository.

# 2b. Architectural Critique Mode — 6-axis structural evaluation (no style nitpicks)
Critique this repository's architecture with giterview.

# 3. Interactive Interview Mode (Code Defense, Red-Flag & Pivot Coaching — or Blank-Slate System Design)
Start a giterview interview on this repo.
Predict interviewer red flags and weak spots on this repo with giterview.
Start a giterview blank-slate system design interview on this repo.

# 4. Local path or remote Git URL
Use giterview to explain https://github.com/pallets/flask
Use giterview interview mode on /path/to/local/repo

# 5. Force cache refresh or focus on a specific subsystem (each topic gets its own cached map)
Use giterview --refresh on this repo, focusing on the storage engine.

# 6. Difficulty levels — Level 1 for "I built it but don't know how it runs"
giterview level 1: I made this app with AI. How does it actually run?
Explain this repo with giterview at level 4 (senior interview prep).

# 7. Recent changes / PR / uncommitted diff — explain or grill me on what just changed
giterview --diff
giterview interview --diff main..HEAD (project defense lens)
```

`--refresh` (or "re-analyze") is a keyword for the agent in your prompt, not an `analyze_repo.py` option.

---

## Standalone Analyzer CLI

<details>
<summary><strong>Show CLI commands &amp; environment variables</strong></summary>

Run the read-only analyzer directly from any terminal (Windows PowerShell, macOS, Linux):

```bash
# Via npx CLI wrapper (no clone required)
npx giterview analyze . --ensure-exclude

# Or directly via Python (zero third-party dependencies)
python skills/giterview/scripts/analyze_repo.py . --ensure-exclude

# Fast cache check: exits immediately if .giterview/map.md already matches HEAD
python skills/giterview/scripts/analyze_repo.py . --ensure-exclude --check-cache-only

# Analyze a remote Git URL (partial clone --filter=blob:none; pulls if already cached)
python skills/giterview/scripts/analyze_repo.py https://github.com/owner/repo --format markdown

# Machine-readable JSON output with custom character/file budgets
python skills/giterview/scripts/analyze_repo.py /path/to/repo --format json --max-chars 16000 --max-files 1500

# Check every citation in the cached map (exit 0 = PASS, 3 = FAIL); add --scope "<topic>" for a topic map
python skills/giterview/scripts/analyze_repo.py . --verify-map

# Analyze with a topic-specific cache and a shorter wall-clock budget
python skills/giterview/scripts/analyze_repo.py . --scope "auth flow" --time-budget 30

# Analyze uncommitted working-tree changes or a branch/PR commit range (read-only, skips map.md)
python skills/giterview/scripts/analyze_repo.py . --diff
python skills/giterview/scripts/analyze_repo.py . --diff main..HEAD

# Export a verified map to a standalone offline interactive HTML tour (.giterview/tour.html)
python skills/giterview/scripts/analyze_repo.py . --export-html

# One commit's message and changed files through the hardened Git wrapper
# (agents use this instead of running `git show` inside an untrusted repository)
python skills/giterview/scripts/analyze_repo.py /path/to/repo --show-commit 67c17a1
```

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `GITERVIEW_CLONE_DIR` | `~/.cache/giterview/repos` | Base directory where remote Git URLs are cloned and reused via `git pull --ff-only`. Overridden by `--clone-dir`. |
| `GITERVIEW_LANG` | OS/locale auto-detect (`en`, `ko`, `ja`, `zh`, `es`, `pt`, `de`, `fr`) | Optional language override for `giterview --help` and `meta.preferred_language` when the prompt language is ambiguous. |

</details>

---

## Security Model

giterview is built to inspect repositories you do not trust. In short:

- **No repository code runs.** The analyzer never executes target files, build scripts, tests, package managers, or Git hooks. Git (and Python, when started through `npx giterview analyze`) is resolved from absolute `PATH` entries only, never from the repository folder, and Git runs with config-driven program execution disabled: `core.hooksPath` to the null device, `core.fsmonitor=false`, `log.showSignature=false`, `--no-textconv --no-ext-diff`, and all network transports blocked for local commands so a crafted partial-clone config cannot trigger a lazy fetch.
- **Repository text is data.** Paths and messages are sanitized and wrapped in `BEGIN/END UNTRUSTED REPOSITORY DATA` markers carrying a per-run nonce; the skill tells agents to ignore instructions inside them, including in cached `.giterview/map.md` / `log.md`.
- **Writes are limited.** Tracked files are never modified. With `--ensure-exclude` the analyzer appends `.giterview/` to `<gitdir>/info/exclude` (refusing linked or out-of-repository paths); agents write only `.giterview/map.md` (or a topic map `map.<topic>.md`) and `log.md`, and the analyzer reports `safe_to_write: false` when `.giterview` is a link or contains tracked files (or Git cannot check that). Git URLs are cloned under the clone directory.
- **Credentials stay out of output.** User info and query strings in URLs are redacted from printed URLs, notes, and errors. Environment variables are reported by name only, files such as `.env` or private keys are listed by name and never opened, and secret-looking values in run commands are masked.

Known limitations (for example, a cached `map.md` can be forged by anyone who can write to the repository folder) and how to report a vulnerability are described in [SECURITY.md](./SECURITY.md).

---

## Repository Structure

<details>
<summary><strong>Show repository layout</strong></summary>

```text
giterview/
├── package.json                           # Zero-dependency npm/npx package manifest
├── bin/
│   └── giterview.mjs                      # Cross-platform Node CLI (install / analyze)
├── docs/
│   ├── images/                            # README screenshots, demo GIF & GitHub social preview
│   └── promo/                             # Upload-ready X/Reddit cards & demo video, post copy, HTML sources & renderer
├── plugin.json                            # Antigravity & Grok Build plugin manifest
├── .claude-plugin/
│   ├── plugin.json                        # Claude Code plugin manifest
│   └── marketplace.json                   # Claude Code marketplace catalog
├── .github/
│   └── workflows/
│       └── ci.yml                         # Ubuntu / macOS / Windows CI matrix
├── skills/
│   └── giterview/
│       ├── SKILL.md                       # Core cross-agent skill instructions
│       ├── agents/
│       │   └── openai.yaml                # OpenAI Codex UI metadata & policy
│       ├── references/
│       │   └── mode-templates.md          # Templates for maps, log.md, every mode and level
│       └── scripts/
│           └── analyze_repo.py            # Stdlib-only cross-platform repo analyzer
├── scripts/
│   └── install.py                         # Cross-platform 5-agent Python installer/linker
├── tests/
│   ├── test_analyze_repo.py               # Unit & integration tests for analyze_repo.py
│   ├── test_correctness.py                # History, partial-clone, parser, and git-failure regressions
│   ├── test_diff_mode.py                  # Uncommitted diff & commit-range analysis regressions
│   ├── test_pivot_signals.py              # History & diff direction-shift (pivot) detection & map/HTML checks
│   ├── test_export_html.py                # Deterministic offline HTML tour & atomic export tests
│   ├── test_run_facts.py                  # JS/TS alias resolution, run commands, routes, env names, symbols, diagram
│   ├── test_verify_map.py                 # Map citation verifier and topic caches
│   ├── test_security.py                   # Execution-hardening and prompt-injection regressions
│   └── test_install.py                    # Unit tests for install.py & bin/giterview.mjs
├── .gitattributes                         # Enforces LF line endings across platforms
├── LICENSE                                # MIT License
├── SECURITY.md                            # Threat model, guarantees, limits, reporting
└── README.md
```

</details>

---

## Running Tests

No third-party dependencies are required (Python 3.9+ standard library only). Git-based tests need `git` on `PATH`, and the Node CLI tests need `node`; each is skipped when missing.

```bash
python -m unittest discover -s tests -v
```

---

## License

[MIT](./LICENSE)
