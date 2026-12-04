#!/usr/bin/env node
/**
 * Zero-dependency cross-platform CLI for installing or running giterview.
 *
 * Usage:
 *   npx giterview                         # Install skill to all 5 agents (copy mode)
 *   npx giterview install --agents claude,codex
 *   npx giterview install --all --uninstall
 *   npx giterview analyze [target] [--format json|markdown] [--ensure-exclude]
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PKG_ROOT = path.resolve(__dirname, "..");
const SKILL_NAME = "giterview";
const SKILL_SOURCE = path.join(PKG_ROOT, "skills", SKILL_NAME);
const ANALYZER_PATH = path.join(SKILL_SOURCE, "scripts", "analyze_repo.py");
const PRIMARY_AGENTS = ["antigravity", "claude", "codex", "opencode", "grok"];

if (process.platform === "win32") {
  // Windows searches the current directory before PATH when a program is started by bare name.
  // Disable that for everything this process spawns (python is also resolved to an absolute path).
  process.env.NoDefaultCurrentDirectoryInExePath = "1";
}

function readVersion() {
  try {
    const pkg = JSON.parse(fs.readFileSync(path.join(PKG_ROOT, "package.json"), "utf8"));
    return pkg.version || "0.1.0";
  } catch {
    return "0.1.0";
  }
}

function defaultTargets(homeDir) {
  const base = homeDir ? path.resolve(homeDir) : os.homedir();
  return {
    antigravity: path.join(base, ".gemini", "config", "skills", SKILL_NAME),
    claude: path.join(base, ".claude", "skills", SKILL_NAME),
    codex: path.join(base, ".codex", "skills", SKILL_NAME),
    opencode: path.join(base, ".config", "opencode", "skills", SKILL_NAME),
    grok: path.join(base, ".grok", "skills", SKILL_NAME),
    agents: path.join(base, ".agents", "skills", SKILL_NAME),
  };
}

function lstatSafe(p) {
  try {
    return fs.lstatSync(p);
  } catch {
    return null;
  }
}

function isAbsolutePathEntry(entry) {
  if (process.platform === "win32") {
    return /^[A-Za-z]:[\\/]/.test(entry) || /^[\\/]{2}[^\\/]/.test(entry);
  }
  return entry.startsWith("/");
}

/**
 * Resolve an executable from absolute PATH entries only. Never consults the current directory,
 * which is usually the repository being analyzed (a planted python.exe there must not run).
 */
function findExecutable(name) {
  const fileName = process.platform === "win32" && !name.toLowerCase().endsWith(".exe") ? `${name}.exe` : name;
  for (const raw of (process.env.PATH || "").split(path.delimiter)) {
    const entry = raw.trim().replace(/^"(.*)"$/, "$1");
    if (!entry || !isAbsolutePathEntry(entry)) continue;
    const candidate = path.join(entry, fileName);
    const st = lstatSafe(candidate);
    if (!st || st.isDirectory()) continue;
    if (process.platform !== "win32") {
      try {
        fs.accessSync(candidate, fs.constants.X_OK);
      } catch {
        continue;
      }
    }
    return candidate;
  }
  return null;
}

function removeExisting(dest) {
  const st = lstatSafe(dest);
  if (!st) return;
  if (st.isSymbolicLink()) {
    fs.unlinkSync(dest);
    return;
  }
  fs.rmSync(dest, { recursive: true, force: true });
}

function installToTarget(dest, { linkMode, force, dryRun }) {
  if (!fs.existsSync(path.join(SKILL_SOURCE, "SKILL.md"))) {
    throw new Error(`Skill source missing SKILL.md: ${SKILL_SOURCE}`);
  }

  const existing = lstatSafe(dest);
  if (existing) {
    if (!force) {
      return `skipped (exists; pass --force to replace): ${dest}`;
    }
    if (!dryRun) {
      removeExisting(dest);
    }
  }

  if (dryRun) {
    const mode = linkMode ? (process.platform === "win32" ? "junction" : "symlink") : "copy";
    return `dry-run (${mode}): ${dest} -> ${SKILL_SOURCE}`;
  }

  fs.mkdirSync(path.dirname(dest), { recursive: true });
  if (linkMode) {
    try {
      const linkType = process.platform === "win32" ? "junction" : "dir";
      fs.symlinkSync(SKILL_SOURCE, dest, linkType);
      return `linked (${linkType}): ${dest} -> ${SKILL_SOURCE}`;
    } catch {
      fs.cpSync(SKILL_SOURCE, dest, { recursive: true });
      return `copied (link fallback): ${dest}`;
    }
  }

  fs.cpSync(SKILL_SOURCE, dest, { recursive: true });
  return `copied: ${dest}`;
}

function uninstallFromTarget(dest, { dryRun }) {
  if (!lstatSafe(dest)) {
    return `not installed: ${dest}`;
  }
  if (dryRun) {
    return `dry-run (remove): ${dest}`;
  }
  removeExisting(dest);
  return `removed: ${dest}`;
}

function printHelp() {
  console.log(`giterview v${readVersion()} — Cross-agent repository architecture Q&A & interview skill

Usage:
  giterview [install] [options]   Install (or uninstall) giterview skill into coding agents
  giterview analyze [args...]     Run the read-only repository analyzer (requires Python 3.9+)
  giterview --version | --help

Install Options:
  --all                           Target all 5 agents: antigravity, claude, codex, opencode, grok (default)
  --agents <list>                 Comma-separated targets: antigravity,claude,codex,opencode,grok,agents
  --include-universal             Also target ~/.agents/skills/giterview
  --link                          Create symlink/junction instead of copying (default: copy, safe for npx)
  --force                         Replace existing installation at target path
  --uninstall                     Remove giterview from selected agent paths
  --dry-run                       Print planned actions without writing files
  --home <path>                   Override home directory (for testing)

Examples:
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude`);
}

function runInstall(args) {
  let all = false;
  let agentsCsv = "";
  let includeUniversal = false;
  let linkMode = false;
  let force = false;
  let uninstall = false;
  let dryRun = false;
  let homeDir = null;

  for (let i = 0; i < args.length; i += 1) {
    const arg = args[i];
    if (arg === "--all") all = true;
    else if (arg === "--include-universal") includeUniversal = true;
    else if (arg === "--link") linkMode = true;
    else if (arg === "--copy") linkMode = false;
    else if (arg === "--force" || arg === "-f") force = true;
    else if (arg === "--uninstall") uninstall = true;
    else if (arg === "--dry-run") dryRun = true;
    else if (arg === "--agents" && i + 1 < args.length) {
      agentsCsv = args[++i];
    } else if (arg.startsWith("--agents=")) {
      agentsCsv = arg.slice("--agents=".length);
    } else if (arg === "--home" && i + 1 < args.length) {
      homeDir = args[++i];
    } else if (arg.startsWith("--home=")) {
      homeDir = arg.slice("--home=".length);
    } else if (arg === "--help" || arg === "-h") {
      printHelp();
      return 0;
    } else {
      console.error(`Unknown option: ${arg}`);
      return 2;
    }
  }

  const targets = defaultTargets(homeDir);
  const selected = [];
  if (all) selected.push(...PRIMARY_AGENTS);
  if (agentsCsv) {
    for (const raw of agentsCsv.split(",")) {
      const name = raw.trim().toLowerCase();
      if (!name) continue;
      if (!(name in targets)) {
        console.error(`Unknown agent '${name}'. Valid choices: ${Object.keys(targets).join(", ")}`);
        return 2;
      }
      if (!selected.includes(name)) selected.push(name);
    }
  }
  if (includeUniversal && !selected.includes("agents")) selected.push("agents");
  if (selected.length === 0) selected.push(...PRIMARY_AGENTS);

  for (const agent of selected) {
    const dest = targets[agent];
    const msg = uninstall
      ? uninstallFromTarget(dest, { dryRun })
      : installToTarget(dest, { linkMode, force, dryRun });
    console.log(`[${agent}] ${msg}`);
  }
  return 0;
}

function runAnalyze(args) {
  const candidates = process.platform === "win32" ? ["python", "python3", "py"] : ["python3", "python"];
  for (const name of candidates) {
    const exe = findExecutable(name);
    if (!exe) continue;
    const probe = spawnSync(exe, ["--version"], { stdio: "ignore" });
    if (probe.status === 0) {
      const pyArgs = name === "py" ? ["-3", ANALYZER_PATH, ...args] : [ANALYZER_PATH, ...args];
      const res = spawnSync(exe, pyArgs, { stdio: "inherit" });
      return res.status ?? 1;
    }
  }
  console.error("Python 3.9+ is required to run `giterview analyze`, but no python executable was found in PATH.");
  return 1;
}

function main() {
  const argv = process.argv.slice(2);
  if (argv.includes("--version") || argv.includes("-v")) {
    console.log(readVersion());
    return 0;
  }
  if (argv[0] === "--help" || argv[0] === "-h" || argv[0] === "help") {
    printHelp();
    return 0;
  }
  if (argv[0] === "analyze") {
    return runAnalyze(argv.slice(1));
  }
  if (argv[0] === "install") {
    return runInstall(argv.slice(1));
  }
  return runInstall(argv);
}

process.exitCode = main();
