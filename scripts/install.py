#!/usr/bin/env python3
"""Cross-platform installer for attaching the giterview skill to coding agents.

Supports Antigravity, Claude Code, OpenAI Codex, OpenCode, Grok Build, and the
universal ~/.agents/skills path using only the Python standard library.

Copied installs carry a `.giterview-version` marker (name, version, content digest).
Re-running the installer upgrades a copy whose files still match its marker, and leaves
locally modified or unrecognized copies alone unless --force is given. bin/giterview.mjs
implements the same marker format and digest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
from typing import Dict, List, Optional, Sequence, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

SKILL_NAME = "giterview"


def default_agent_targets(home: Optional[pathlib.Path] = None) -> Dict[str, pathlib.Path]:
    base = home or pathlib.Path.home()
    return {
        "antigravity": base / ".gemini" / "config" / "skills" / SKILL_NAME,
        "claude": base / ".claude" / "skills" / SKILL_NAME,
        "codex": base / ".codex" / "skills" / SKILL_NAME,
        "opencode": base / ".config" / "opencode" / "skills" / SKILL_NAME,
        "grok": base / ".grok" / "skills" / SKILL_NAME,
        "agents": base / ".agents" / "skills" / SKILL_NAME,
    }


PRIMARY_AGENTS = ("antigravity", "claude", "codex", "opencode", "grok")

MARKER_NAME = ".giterview-version"
_EXCLUDED_DIR_NAMES = frozenset({"__pycache__"})
_EXCLUDED_FILE_SUFFIXES = (".pyc",)

# Content digests of releases published before install markers existed. A copied install
# whose files still match one of these is treated like a marked, unmodified install.
LEGACY_RELEASE_DIGESTS: Dict[str, str] = {
    "sha256:118beea60e52b50e59332555ec52a04e94a67f2068b47e02d4f707a51fb9080b": "0.1.0",
}


def repo_skill_source() -> pathlib.Path:
    return (pathlib.Path(__file__).resolve().parent.parent / "skills" / SKILL_NAME).resolve()


def package_version() -> str:
    try:
        data = json.loads((pathlib.Path(__file__).resolve().parent.parent / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "0.0.0"
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) and version else "0.0.0"


def _is_link_or_junction(path: pathlib.Path) -> bool:
    if path.is_symlink():
        return True
    if os.name == "nt":
        is_junc = getattr(os.path, "isjunction", None)
        if callable(is_junc):
            try:
                if is_junc(path):
                    return True
            except OSError:
                pass
        try:
            st = os.lstat(path)
            # FILE_ATTRIBUTE_REPARSE_POINT (0x0400) detects Windows Junctions (including broken ones)
            return bool(getattr(st, "st_file_attributes", 0) & 0x0400)
        except OSError:
            return False
    return False


def _create_junction(source: pathlib.Path, dest: pathlib.Path) -> bool:
    """Create a Windows directory junction without a shell or PATH lookup.

    Junctions need no Administrator rights or Developer Mode. Calling the API directly (instead
    of `cmd /c mklink /J`) keeps paths containing &, %, or ^ intact and cannot pick up a
    cmd.exe from the current directory.
    """
    try:
        import _winapi  # CPython on Windows

        _winapi.CreateJunction(str(source), str(dest))
        return True
    except (ImportError, AttributeError, OSError):
        return False


def _path_present(path: pathlib.Path) -> bool:
    return path.exists() or path.is_symlink() or _is_link_or_junction(path)


def _skill_files(root: pathlib.Path) -> List[str]:
    """Relative POSIX paths of the regular files that make up a skill copy (no marker/bytecode/links)."""
    found: List[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in _EXCLUDED_DIR_NAMES and not _is_link_or_junction(pathlib.Path(dirpath, d))
        ]
        for name in filenames:
            full = pathlib.Path(dirpath, name)
            if name.endswith(_EXCLUDED_FILE_SUFFIXES) or _is_link_or_junction(full):
                continue
            rel = full.relative_to(root).as_posix()
            if rel != MARKER_NAME:
                found.append(rel)
    return sorted(found, key=lambda rel: rel.encode("utf-8"))


def skill_tree_digest(root: pathlib.Path) -> str:
    """sha256 over each file's path, size, and bytes in UTF-8 path order (same as bin/giterview.mjs)."""
    digest = hashlib.sha256()
    for rel in _skill_files(root):
        data = (root / rel).read_bytes()
        digest.update(rel.encode("utf-8") + b"\0" + str(len(data)).encode("ascii") + b"\0")
        digest.update(data)
    return "sha256:" + digest.hexdigest()


def read_install_marker(dest: pathlib.Path) -> Optional[Dict[str, str]]:
    marker = dest / MARKER_NAME
    try:
        if _is_link_or_junction(marker) or not marker.is_file():
            return None
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("name") != SKILL_NAME:
        return None
    version, digest = data.get("version"), data.get("digest")
    if not isinstance(version, str) or not isinstance(digest, str):
        return None
    return {"version": version, "digest": digest}


def _write_install_marker(dest: pathlib.Path, version: str) -> None:
    payload = {"name": SKILL_NAME, "version": version, "digest": skill_tree_digest(dest)}
    (dest / MARKER_NAME).write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))


def _copy_skill(source: pathlib.Path, dest: pathlib.Path, version: str) -> None:
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", MARKER_NAME))
    _write_install_marker(dest, version)


def _version_tuple(version: str) -> Optional[Tuple[int, int, int]]:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", version or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def _is_newer(installed: str, current: str) -> bool:
    a, b = _version_tuple(installed), _version_tuple(current)
    return a is not None and b is not None and a > b


def installed_copy_state(source: pathlib.Path, dest: pathlib.Path) -> Tuple[str, Optional[str]]:
    """Classify an existing copied install as current, pristine (upgradable), modified, or unknown."""
    marker = read_install_marker(dest)
    on_disk = skill_tree_digest(dest)
    if marker is not None:
        if on_disk != marker["digest"]:
            return "modified", marker["version"]
        installed: Optional[str] = marker["version"]
    elif on_disk in LEGACY_RELEASE_DIGESTS:
        installed = LEGACY_RELEASE_DIGESTS[on_disk]
    else:
        return "unknown", None
    if on_disk == skill_tree_digest(source):
        return "current", installed
    return "pristine", installed


def _remove_existing(dest: pathlib.Path) -> None:
    if _is_link_or_junction(dest):
        if os.name == "nt" and not dest.is_symlink():
            try:
                dest.rmdir()
                return
            except OSError:
                pass
        dest.unlink()
    elif dest.is_dir():
        shutil.rmtree(dest)
    elif dest.exists():
        dest.unlink()


def install_to_target(
    source: pathlib.Path,
    dest: pathlib.Path,
    copy_mode: bool = False,
    force: bool = False,
    dry_run: bool = False,
    version: Optional[str] = None,
) -> str:
    """Install skill from source to dest via junction/symlink or copy.

    Without --force an existing copy is replaced only when it still matches its install
    marker (or a known pre-marker release) and is not newer than this package.
    """
    if not source.is_dir() or not (source / "SKILL.md").is_file():
        raise FileNotFoundError(f"Skill source missing SKILL.md: {source}")
    version = version or package_version()
    upgrade_from: Optional[str] = None

    if _path_present(dest):
        # Check if already pointing to the exact same source (and not broken)
        if _is_link_or_junction(dest) and dest.exists():
            try:
                if dest.resolve() == source.resolve() and not copy_mode:
                    return f"unchanged (already linked): {dest}"
            except OSError:
                pass
        if not force:
            if _is_link_or_junction(dest) or not dest.is_dir():
                return f"skipped (exists; pass --force to replace): {dest}"
            state, installed = installed_copy_state(source, dest)
            if state == "current":
                return f"unchanged (up to date, v{installed}): {dest}"
            if state == "modified":
                return f"skipped (modified since install; pass --force to replace): {dest}"
            if state == "unknown" or installed is None:
                return f"skipped (exists without a giterview version marker; pass --force to replace): {dest}"
            if _is_newer(installed, version):
                return f"skipped (installed v{installed} is newer than v{version}; pass --force to downgrade): {dest}"
            upgrade_from = installed
        if not dry_run:
            _remove_existing(dest)

    if dry_run:
        mode = "copy" if copy_mode else ("junction" if os.name == "nt" else "symlink")
        if upgrade_from is not None:
            mode = f"upgrade v{upgrade_from} -> v{version}, {mode}"
        return f"dry-run ({mode}): {dest} -> {source}"

    upgraded = f"upgraded v{upgrade_from} -> v{version}, " if upgrade_from is not None else ""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if copy_mode:
        _copy_skill(source, dest, version)
        return f"{upgraded}copied: {dest}"

    if os.name == "nt":
        if _create_junction(source, dest):
            return f"{upgraded}linked (junction): {dest} -> {source}"
        # Fallback to copy if junction fails (e.g. cross-filesystem UNC path)
        _copy_skill(source, dest, version)
        return f"{upgraded}copied (junction fallback): {dest}"

    os.symlink(source, dest, target_is_directory=True)
    return f"{upgraded}linked (symlink): {dest} -> {source}"


def uninstall_from_target(dest: pathlib.Path, dry_run: bool = False) -> str:
    if not _path_present(dest):
        return f"not installed: {dest}"
    if dry_run:
        return f"dry-run (remove): {dest}"
    _remove_existing(dest)
    return f"removed: {dest}"


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Install or uninstall the giterview skill across coding agents."
    )
    parser.add_argument(
        "--agents",
        default="",
        help="Comma-separated targets: antigravity,claude,codex,opencode,grok,agents",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Target all 5 primary agents (antigravity, claude, codex, opencode, grok).",
    )
    parser.add_argument(
        "--include-universal",
        action="store_true",
        help="Also include ~/.agents/skills/giterview alongside selected targets.",
    )
    parser.add_argument(
        "--copy",
        action="store_true",
        help="Copy files instead of creating a symlink/junction.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "Replace existing installations even if modified or unrecognized "
            "(unmodified copies from an earlier version are upgraded automatically)."
        ),
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Remove giterview from selected agent targets.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show actions without modifying the filesystem.",
    )
    parser.add_argument(
        "--home",
        default=None,
        help="Override home directory (primarily for testing).",
    )
    return parser.parse_args(argv)


def resolve_selected_agents(args: argparse.Namespace, targets: Dict[str, pathlib.Path]) -> List[str]:
    selected: List[str] = []
    if args.all:
        selected.extend(PRIMARY_AGENTS)
    if args.agents:
        for item in args.agents.split(","):
            name = item.strip().lower()
            if not name:
                continue
            if name not in targets:
                raise ValueError(f"Unknown agent '{name}'. Valid choices: {', '.join(targets.keys())}")
            if name not in selected:
                selected.append(name)
    if args.include_universal and "agents" not in selected:
        selected.append("agents")
    if not selected:
        selected.extend(PRIMARY_AGENTS)
    return selected


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    home = pathlib.Path(args.home).expanduser().resolve() if args.home else None
    targets = default_agent_targets(home)
    try:
        selected = resolve_selected_agents(args, targets)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    source = repo_skill_source()
    for agent in selected:
        dest = targets[agent]
        if args.uninstall:
            msg = uninstall_from_target(dest, dry_run=args.dry_run)
        else:
            msg = install_to_target(
                source,
                dest,
                copy_mode=args.copy,
                force=args.force,
                dry_run=args.dry_run,
            )
        print(f"[{agent}] {msg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
