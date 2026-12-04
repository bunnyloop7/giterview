#!/usr/bin/env python3
"""Cross-platform installer for attaching the giterview skill to coding agents.

Supports Antigravity, Claude Code, OpenAI Codex, OpenCode, Grok Build, and the
universal ~/.agents/skills path using only the Python standard library.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import sys
from typing import Dict, List, Optional, Sequence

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


def repo_skill_source() -> pathlib.Path:
    return (pathlib.Path(__file__).resolve().parent.parent / "skills" / SKILL_NAME).resolve()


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
) -> str:
    """Install skill from source to dest via junction/symlink or copy."""
    if not source.is_dir() or not (source / "SKILL.md").is_file():
        raise FileNotFoundError(f"Skill source missing SKILL.md: {source}")

    if _path_present(dest):
        # Check if already pointing to the exact same source (and not broken)
        if _is_link_or_junction(dest) and dest.exists():
            try:
                if dest.resolve() == source.resolve() and not copy_mode:
                    return f"unchanged (already linked): {dest}"
            except OSError:
                pass
        if not force:
            return f"skipped (exists; pass --force to replace): {dest}"
        if not dry_run:
            _remove_existing(dest)

    if dry_run:
        mode = "copy" if copy_mode else ("junction" if os.name == "nt" else "symlink")
        return f"dry-run ({mode}): {dest} -> {source}"

    dest.parent.mkdir(parents=True, exist_ok=True)
    if copy_mode:
        shutil.copytree(source, dest)
        return f"copied: {dest}"

    if os.name == "nt":
        if _create_junction(source, dest):
            return f"linked (junction): {dest} -> {source}"
        # Fallback to copy if junction fails (e.g. cross-filesystem UNC path)
        shutil.copytree(source, dest)
        return f"copied (junction fallback): {dest}"

    os.symlink(source, dest, target_is_directory=True)
    return f"linked (symlink): {dest} -> {source}"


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
        help="Replace existing installations at target paths.",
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
