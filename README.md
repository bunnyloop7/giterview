# giterview

[![npm version](https://img.shields.io/npm/v/giterview.svg)](https://www.npmjs.com/package/giterview)
[![CI](https://github.com/bunnyloop7/giterview/actions/workflows/ci.yml/badge.svg)](https://github.com/bunnyloop7/giterview/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](#key-design-highlights)
[![Agents](https://img.shields.io/badge/agents-Antigravity%20%7C%20Claude%20%7C%20Codex%20%7C%20OpenCode%20%7C%20Grok-purple.svg)](#installation)

**Git + Interview** — a clean-room, read-only, cross-agent coding skill that turns any local repository or Git URL into a **cached architecture Q&A** or an **interactive design interview**, grounded strictly in real files, symbols, and Git commits.

Works across **Antigravity**, **Claude Code**, **OpenAI Codex**, **OpenCode**, **Grok Build**, and any agent supporting the [Agent Skills](https://agentskills.io) standard.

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
Use giterview on this repository.
Start a giterview interview on https://github.com/pallets/flask
```

---

## Why `giterview`?

| | Generic *"Explain this repo"* prompt | `giterview` |
|---|---|---|
| **Grounding** | Often skims README and guesses | Extracts Git history, multi-language import graphs, hubs/orchestrators, entrypoints, and cites `file:line`, symbol, and commit SHA |
| **Token Cost** | Re-reads files every session | Builds `<repo>/.giterview/map.md` once per `HEAD` commit and reuses it across Q&A and Interview modes |
| **Active Retention** | Passive summary you forget in 5 minutes | Interactive Interview mode hides the answer, escalates constraints turn-by-turn, and compares your design against the real code |
| **Repo Safety** | May run scripts or leave scratch files | 100% read-only (never executes repo code/hooks), blocks symlink escapes, prompt-injection aware, auto-registers `.giterview/` in `.git/info/exclude` |

---

## Two Learning Modes (Sharing One Cached Map)

### 1. Q&A Explanation Mode *(default)*
Outputs **5–10 core architectural decisions** in a single structured pass:

```markdown
## D1. Tree-Only Git History on Blobless Partial Clones
- **Question (Problem)**: Remote URLs are cloned with `--filter=blob:none` for speed,
  but running `git log --shortstat` forces Git to lazily download hundreds of historical blobs.
- **Constraints**: Must stay fast on large remote repos within a strict timeout without extra tools.
- **Actual Design (Answer)**: Detect `remote.*.promisor = true` and automatically switch commit
  sizing from `--shortstat` to tree-only `--name-only` (0 historical blob fetches).
- **Alternatives & Tradeoffs**: Shallow clones (`--depth=50`) lose initial architecture commits;
  tree-only mode keeps full commit history while trading exact line counts for zero network stalls.
- **Evidence**: `skills/giterview/scripts/analyze_repo.py:L670-L735` (`is_partial_clone`, `extract_git_history`), commit `67c17a1`
```

### 2. Interactive Interview Mode
Reuses the exact same `map.md` without spoiling the repository's answer:

```markdown
### Interview Question 1/4: Local Cache Without Polluting Target Repos
Scenario: Your analysis tool writes a reusable `map.md` and `log.md` inside any Git repo
a user inspects—including repos they don't own. How would you store these files so `git status`
stays completely clean without modifying `.gitignore`?

> User: Put them in `.giterview/` and add `.giterview/` to `.git/info/exclude`.

Good call — keeping ignore rules repo-local avoids dirtying tracked files.
New Constraint: The user runs your tool inside a `git worktree`, where `.git` is a file
(`gitdir: ...`) instead of a directory. How would you locate the exclude file reliably?

> User: Ask Git itself via `git rev-parse --git-path info/exclude`.

### Debrief
- Matches actual implementation: `ensure_git_exclude()` in `skills/giterview/scripts/analyze_repo.py`
- Bonus edge case handled in code: idempotent deduplication + trailing newline guard.
```

*(If you get stuck at any step, ask for a **hint** first, then neutral **A/B/C choices**.)*

---

## Key Design Highlights

- **Shared Architecture Cache (Token-Efficient)**: Stores `<repo>/.giterview/map.md` (keyed by `HEAD` commit) and `<repo>/.giterview/log.md` (append-only session log). Fast `--check-cache-only` exits immediately on cache hits.
- **Zero Git Pollution**: Automatically registers `.giterview/` in `<gitdir>/info/exclude` (including Git worktrees), leaving `git status` and `.gitignore` untouched.
- **Cross-Platform Analyzer (`bash`-free)**: `skills/giterview/scripts/analyze_repo.py` uses only the Python 3.9+ standard library and runs identically on Windows (PowerShell), macOS, and Linux.
- **Multi-Language Static Analysis**: Extracts entrypoints, external dependencies, and internal import graphs (hub & orchestrator modules) across **JavaScript/TypeScript, Python, Go, Rust, Java/Kotlin, and C/C++**, combined with Git history signals (initial commits, architecture commits, largest commits, and hot files).
- **Large-Repo Safe**: Prioritizes core source directories (`src/`, `lib/`, `pkg/`, `internal/`, etc.), filters lockfiles, vendor/build outputs, binaries, and tests from core rankings, and enforces deterministic `--max-chars` and `--max-files` budgets.
- **Strictly Read-Only & Prompt-Injection Aware**: Never executes target repository code, installers, build scripts, tests, or Git hooks (`core.hooksPath`, `core.fsmonitor=false`, `core.symlinks=false`, `protocol.ext.allow=never`). Rejects symlink escapes outside the repository root and treats all repository text as untrusted data.
- **Low Trigger Noise**: Scoped skill metadata prevents accidental activation during routine coding, bug fixing, or PR reviews.

---

## Installation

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

### Option 3: Local Clone + Python Installer (Symlink / Junction)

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

### Option 4: Per-Agent Setup Reference

| Agent | Native Packaging in Repo | Global Skill Path | Notes / Native Commands |
|---|---|---|---|
| **Antigravity** | Root `plugin.json` + `skills/giterview/` | `~/.gemini/config/skills/giterview` | Discovered automatically in global or workspace `.agents/skills/` |
| **Claude Code** | `.claude-plugin/plugin.json` & `marketplace.json` | `~/.claude/skills/giterview` | `/plugin marketplace add https://github.com/bunnyloop7/giterview` then `/plugin install giterview@giterview-marketplace` |
| **OpenAI Codex** | `skills/giterview/agents/openai.yaml` + `SKILL.md` | `~/.codex/skills/giterview` | Invoke with `$giterview` or natural language; also recognizes `~/.agents/skills/` |
| **OpenCode** | `skills/giterview/SKILL.md` | `~/.config/opencode/skills/giterview` | Also discovers `.opencode/skills/` and `~/.agents/skills/` |
| **Grok Build (xAI)** | Root `plugin.json` + `skills/giterview/` | `~/.grok/skills/giterview` | Compatible with `grok plugin` and `.grok/skills/` / `~/.agents/skills/` |

---

## Usage Examples

Responses automatically match your prompt language (falling back to English if ambiguous).

```text
# 1. Current repository — Q&A Explanation Mode (default)
Use giterview on this repository.

# 2. Interactive Interview Mode
Start a giterview interview on this repo.

# 3. Local path or remote Git URL
Use giterview to explain https://github.com/pallets/flask
Use giterview interview mode on /path/to/local/repo

# 4. Force cache refresh or focus on a specific subsystem
Use giterview --refresh on this repo, focusing on the storage engine.
```

---

## Standalone Analyzer CLI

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
```

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `GITERVIEW_CLONE_DIR` | `~/.cache/giterview/repos` | Base directory where remote Git URLs are cloned and reused via `git pull --ff-only`. Overridden by `--clone-dir`. |

---

## Repository Structure

```text
giterview/
├── package.json                           # Zero-dependency npm/npx package manifest
├── bin/
│   └── giterview.mjs                      # Cross-platform Node CLI (install / analyze)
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
│       │   └── mode-templates.md          # Templates for map.md, log.md, Q&A, Interview
│       └── scripts/
│           └── analyze_repo.py            # Stdlib-only cross-platform repo analyzer
├── scripts/
│   └── install.py                         # Cross-platform 5-agent Python installer/linker
├── tests/
│   ├── test_analyze_repo.py               # Unit & integration tests for analyze_repo.py
│   └── test_install.py                    # Unit tests for install.py & bin/giterview.mjs
├── .gitattributes                         # Enforces LF line endings across platforms
├── LICENSE                                # MIT License
└── README.md
```

---

## Running Tests

No third-party dependencies are required (Python 3.9+ standard library only):

```bash
python -m unittest discover -s tests -v
```

---

## License

[MIT](./LICENSE)
