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

import crypto from "node:crypto";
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

// Copied installs carry this marker (name, version, content digest); scripts/install.py
// writes and reads the same format, so either installer can upgrade the other's copies.
const MARKER_NAME = ".giterview-version";
// Content digests of releases published before install markers existed.
const LEGACY_RELEASE_DIGESTS = new Map([
  ["sha256:118beea60e52b50e59332555ec52a04e94a67f2068b47e02d4f707a51fb9080b", "0.1.0"],
]);
const NUL = Buffer.from([0]);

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

function statSafe(p) {
  try {
    return fs.statSync(p);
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
    const st = statSafe(candidate);
    if (!st || !st.isFile()) continue;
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

/** Relative POSIX paths of the regular files in a skill copy (marker, bytecode, and links excluded). */
function skillFiles(root) {
  const found = [];
  const walk = (dir, prefix) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
      if (entry.isDirectory()) {
        if (entry.name !== "__pycache__") walk(path.join(dir, entry.name), rel);
      } else if (entry.isFile() && !entry.name.endsWith(".pyc") && rel !== MARKER_NAME) {
        found.push(rel);
      }
    }
  };
  walk(root, "");
  return found.sort((a, b) => Buffer.compare(Buffer.from(a, "utf8"), Buffer.from(b, "utf8")));
}

/** sha256 over each file's path, size, and bytes in UTF-8 path order (same as scripts/install.py). */
function skillTreeDigest(root) {
  const hash = crypto.createHash("sha256");
  for (const rel of skillFiles(root)) {
    const data = fs.readFileSync(path.join(root, ...rel.split("/")));
    hash.update(Buffer.from(rel, "utf8"));
    hash.update(NUL);
    hash.update(Buffer.from(String(data.length), "ascii"));
    hash.update(NUL);
    hash.update(data);
  }
  return `sha256:${hash.digest("hex")}`;
}

function readInstallMarker(dest) {
  const markerPath = path.join(dest, MARKER_NAME);
  const st = lstatSafe(markerPath);
  if (!st || !st.isFile()) return null;
  try {
    const data = JSON.parse(fs.readFileSync(markerPath, "utf8"));
    if (data && data.name === SKILL_NAME && typeof data.version === "string" && typeof data.digest === "string") {
      return { version: data.version, digest: data.digest };
    }
  } catch {
    // Unreadable or invalid marker: treat the copy as unrecognized.
  }
  return null;
}

function copySkill(dest, version) {
  fs.cpSync(SKILL_SOURCE, dest, {
    recursive: true,
    filter: (src) => {
      const base = path.basename(src);
      return base !== "__pycache__" && !base.endsWith(".pyc") && base !== MARKER_NAME;
    },
  });
  const marker = { name: SKILL_NAME, version, digest: skillTreeDigest(dest) };
  fs.writeFileSync(path.join(dest, MARKER_NAME), `${JSON.stringify(marker, null, 2)}\n`, "utf8");
}

function versionTuple(version) {
  const m = /^([0-9]+)[.]([0-9]+)[.]([0-9]+)/.exec(version || "");
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
}

function isNewer(installed, current) {
  const a = versionTuple(installed);
  const b = versionTuple(current);
  if (!a || !b) return false;
  for (let i = 0; i < 3; i += 1) {
    if (a[i] !== b[i]) return a[i] > b[i];
  }
  return false;
}

/** Classify an existing copied install as current, pristine (upgradable), modified, or unknown. */
function installedCopyState(dest) {
  const marker = readInstallMarker(dest);
  const onDisk = skillTreeDigest(dest);
  let installed;
  if (marker) {
    if (onDisk !== marker.digest) return { state: "modified", installed: marker.version };
    installed = marker.version;
  } else if (LEGACY_RELEASE_DIGESTS.has(onDisk)) {
    installed = LEGACY_RELEASE_DIGESTS.get(onDisk);
  } else {
    return { state: "unknown", installed: null };
  }
  return { state: onDisk === skillTreeDigest(SKILL_SOURCE) ? "current" : "pristine", installed };
}

function installToTarget(dest, { linkMode, force, dryRun }) {
  if (!fs.existsSync(path.join(SKILL_SOURCE, "SKILL.md"))) {
    throw new Error(`Skill source missing SKILL.md: ${SKILL_SOURCE}`);
  }
  const version = readVersion();
  let upgradeFrom = null;

  const existing = lstatSafe(dest);
  if (existing) {
    if (existing.isSymbolicLink() && linkMode) {
      try {
        if (fs.realpathSync(dest) === fs.realpathSync(SKILL_SOURCE)) {
          return `unchanged (already linked): ${dest}`;
        }
      } catch {
        // Broken link; fall through to force/skip handling.
      }
    }
    if (!force) {
      if (existing.isSymbolicLink() || !existing.isDirectory()) {
        return `skipped (exists; pass --force to replace): ${dest}`;
      }
      // Without --force, only replace a copy that still matches what an installer wrote.
      const { state, installed } = installedCopyState(dest);
      if (state === "current") return `unchanged (up to date, v${installed}): ${dest}`;
      if (state === "modified") return `skipped (modified since install; pass --force to replace): ${dest}`;
      if (state === "unknown") {
        return `skipped (exists without a giterview version marker; pass --force to replace): ${dest}`;
      }
      if (isNewer(installed, version)) {
        return `skipped (installed v${installed} is newer than v${version}; pass --force to downgrade): ${dest}`;
      }
      upgradeFrom = installed;
    }
    if (!dryRun) {
      removeExisting(dest);
    }
  }

  if (dryRun) {
    let mode = linkMode ? (process.platform === "win32" ? "junction" : "symlink") : "copy";
    if (upgradeFrom !== null) mode = `upgrade v${upgradeFrom} -> v${version}, ${mode}`;
    return `dry-run (${mode}): ${dest} -> ${SKILL_SOURCE}`;
  }

  const upgraded = upgradeFrom !== null ? `upgraded v${upgradeFrom} -> v${version}, ` : "";
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  if (linkMode) {
    try {
      const linkType = process.platform === "win32" ? "junction" : "dir";
      fs.symlinkSync(SKILL_SOURCE, dest, linkType);
      return `${upgraded}linked (${linkType}): ${dest} -> ${SKILL_SOURCE}`;
    } catch {
      copySkill(dest, version);
      return `${upgraded}copied (link fallback): ${dest}`;
    }
  }

  copySkill(dest, version);
  return `${upgraded}copied: ${dest}`;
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
  --force                         Replace existing installation even if modified or unrecognized
                                  (unmodified copies from an earlier version are upgraded automatically)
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
  const versionCheck = "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)";
  for (const name of candidates) {
    const exe = findExecutable(name);
    if (!exe) continue;
    const probeArgs = name === "py" ? ["-3", "-c", versionCheck] : ["-c", versionCheck];
    const probe = spawnSync(exe, probeArgs, { stdio: "ignore" });
    if (probe.status === 0) {
      const pyArgs = name === "py" ? ["-3", ANALYZER_PATH, ...args] : [ANALYZER_PATH, ...args];
      const res = spawnSync(exe, pyArgs, { stdio: "inherit" });
      return res.status ?? 1;
    }
  }
  console.error("Python 3.9+ is required to run `giterview analyze`, but no compatible python executable was found in PATH.");
  return 1;
}

function main() {
  const argv = process.argv.slice(2);
  if (argv[0] === "--version" || argv[0] === "-v") {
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
