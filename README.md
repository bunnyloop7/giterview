# giterview

**Git + Interview** — a clean-room, cross-agent coding skill that analyzes any local repository or Git URL in read-only mode and helps you learn and articulate its core architectural decisions.

Works across **Antigravity**, **Claude Code**, **OpenAI Codex**, **OpenCode**, **Grok Build**, and any agent supporting the [Agent Skills](https://agentskills.io) standard.

---

## Why `giterview`?

Reading a codebase top-to-bottom is slow, and asking an AI to "explain this repo" usually produces generic summaries. `giterview` extracts real architectural signals first (Git history, multi-language import graphs, entrypoints, design docs, dependencies), caches a shared architecture map once per commit, and lets you learn in two token-efficient modes:

1. **Q&A Explanation Mode *(default)***:
   Outputs **5–10 core architectural decisions** in one pass using a strict structure:
   `Question (Problem) → Constraints → Actual Design (Answer) → Alternatives & Tradeoffs → Exact File · Symbol · Commit Evidence`.
2. **Interactive Interview Mode**:
   Turns the same cached architecture map into a one-question-at-a-time design interview. It hides the repository's actual solution, adds realistic constraints step-by-step as you answer, offers graduated help (**Hint → A/B/C Choices**) if you get stuck, and closes with concrete feedback, exact code references, and a session log.

---

## Key Design Highlights

- **Shared Architecture Cache (Token-Efficient)**: Stores `<repo>/.giterview/map.md` (keyed by `HEAD` commit) and `<repo>/.giterview/log.md` (append-only session log). Switching between Q&A and Interview mode reuses `map.md` without re-scanning the codebase.
- **Zero Git Pollution**: Automatically registers `.giterview/` in `<gitdir>/info/exclude` (including Git worktrees), leaving the target repository's `git status` and `.gitignore` untouched.
- **Cross-Platform Analyzer (`bash`-free)**: `skills/giterview/scripts/analyze_repo.py` uses only the Python 3.9+ standard library and runs identically on Windows (PowerShell), macOS, and Linux.
- **Multi-Language Static Analysis**: Extracts entrypoints, external dependencies, and internal import graphs (hub & orchestrator modules) across **JavaScript/TypeScript, Python, Go, Rust, Java/Kotlin, and C/C++**, combined with Git history signals (initial commits, architecture commits, largest commits, and hot files).
- **Large-Repo Safe**: Filters lockfiles, vendor/build directories, minified/generated files, binaries, and tests from core graph/hot-file rankings, and enforces deterministic `--max-chars` and `--max-files` budgets.
- **Strictly Read-Only & Prompt-Injection Aware**: Never executes target repository code, installers, build scripts, tests, or Git hooks (`core.hooksPath`, `core.fsmonitor=false`, `core.symlinks=false`, `protocol.ext.allow=never`). Rejects symlink escapes outside the repository root and treats all repository text as untrusted data.
- **Fast Partial-Clone History**: Automatically detects `--filter=blob:none` promisor clones and switches Git history analysis to tree-only `--name-only` mode so large remote repositories never stall downloading historical blobs.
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

Install into all 5 agents directly from GitHub (copies skill files safely out of the temporary `npx` cache):

```bash
npx github:bunnyloop7/giterview
# Or select specific agents / replace existing:
npx github:bunnyloop7/giterview install --agents antigravity,claude,codex,opencode,grok --force
# Once published to npm:
npx giterview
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

### 1. Current Repository — Q&A Explanation Mode (Default)
```text
Use giterview on this repository.
```

### 2. Interactive Interview Mode
```text
Start a giterview interview on this repo.
```

### 3. Local Path or Remote Git URL
```text
Use giterview to explain https://github.com/pallets/flask
Use giterview interview mode on /path/to/local/repo
```

### 4. Force Cache Refresh or Focus on a Subsystem
```text
Use giterview --refresh on this repo, focusing on the storage engine.
```

---

## Standalone Analyzer CLI

You can also run the read-only repository analyzer directly from any terminal (Windows PowerShell, macOS, Linux):

```bash
# Analyze current directory (Markdown output, registers .giterview/ in .git/info/exclude)
python skills/giterview/scripts/analyze_repo.py . --ensure-exclude

# Fast cache check: exits immediately if .giterview/map.md already matches HEAD
python skills/giterview/scripts/analyze_repo.py . --ensure-exclude --check-cache-only

# Analyze a remote Git URL (uses partial clone --filter=blob:none; pulls if already cached)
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
