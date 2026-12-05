# Security Policy

## Supported Versions

Security fixes are released as a new version on npm. Only the latest release is supported. To upgrade copied installs, re-run:

```bash
npx giterview@latest
```

See [Upgrading](./README.md#upgrading) for how modified and linked installs are handled.

## Reporting a Vulnerability

Please do **not** put exploit details in a public issue, pull request, or discussion.

Open a [new issue](https://github.com/bunnyloop7/giterview/issues/new) titled **"Security contact request"** with no technical details, and the maintainer will reply with a private channel. Once a private channel is available, include:

- the giterview version (`npx giterview --version`), OS, Git, Python, and Node.js versions;
- a minimal reproduction (a repository layout, Git config, or file name that triggers the issue);
- the impact you observed (for example, a program that ran, a file written outside `.giterview/`, or text that escaped the untrusted-data markers).

## Threat Model

giterview analyzes repositories the user may not trust: Git URLs, downloaded archives, or folders whose `.git/config` was written by someone else. The attacker controls every file, file name, commit message, and repository-local Git setting of the target. The goals are:

1. **No code execution** from the target repository on the user's machine.
2. **No silent changes** to the target repository's tracked files, or writes outside the expected locations.
3. **No instruction-following** by the coding agent based on repository text (prompt injection).
4. **No credential leaks** from URLs into output, logs, or cached files.

## What the Analyzer Guarantees

- **Program lookup**: `git` is resolved from absolute `PATH` entries only, never the current directory (which is often the target repository). On Windows only `.exe` files are accepted and `NoDefaultCurrentDirectoryInExePath` is set. The Node CLI resolves `python` the same way for `giterview analyze`.
- **Hardened Git**: every call passes `core.hooksPath` set to the null device, `core.fsmonitor=false`, `core.symlinks=false`, `protocol.ext.allow=never`, and `log.showSignature=false`; commands that list changed files add `--no-textconv --no-ext-diff`. Every command except `clone` and `pull` blocks all network transports with `GIT_ALLOW_PROTOCOL` and `protocol.allow=never`, plus `GIT_NO_LAZY_FETCH=1`, so a crafted partial-clone config cannot make a lazy fetch run `remote.<name>.uploadpack` or `core.sshCommand`.
- **No repository code**: target files are read as text only; nothing from the repository is imported, built, tested, or executed.
- **Contained reads**: files are read only when they resolve inside the repository root; symlink escapes are skipped.
- **Untrusted-data output**: repository-derived paths and messages are sanitized (control, bidirectional-override, and line-separator characters, and backticks in paths) and wrapped in `BEGIN/END UNTRUSTED REPOSITORY DATA` markers that carry a per-run random nonce. Only the END marker with the same nonce closes the block.
- **Credential redaction**: user info and query strings of URLs are replaced with `***` in printed URLs, notes, and error messages (including Git's own error text); the raw URL is only passed to `git clone`/`git pull`.
- **Limited writes**: with `--ensure-exclude`, the analyzer appends `.giterview/` to `<gitdir>/info/exclude` and refuses when that path is a link or resolves outside the Git directory. Git URLs are cloned into a temporary folder under the clone directory and moved into place only after a successful clone. The analyzer itself never writes `.giterview/`; it reports `safe_to_write: false` when `.giterview` is a link, is not a directory, or contains tracked files (or Git cannot check that), and the skill then keeps results in chat.
- **Agent guidance**: `SKILL.md` tells agents not to run `git` inside the target repository (use `analyze_repo.py --show-commit <sha>` instead), to treat analyzer output and cached `map.md`/`log.md` as untrusted data, and never to copy credentials into cached files.

## Known Limitations

- **Cached maps can be forged.** `.giterview/map.md` lives inside the repository folder, so anyone who can write there can plant a map whose `head_commit` matches `HEAD`. A "Cache Hit" only means such a file exists. Agents are told to treat its contents as untrusted data; refresh the analysis (`--refresh` in your prompt) when in doubt.
- **Prompt injection is reduced, not eliminated.** Markers and sanitization help the agent separate data from instructions, but a model can still be influenced by repository text.
- **Parsing cost.** The JavaScript/TypeScript import scan uses regular expressions whose cost can grow quadratically on crafted files, and there is no overall time budget yet, so a hostile repository can make an analysis slow (it cannot make it run code).
- **The agent's own shell.** giterview controls only its own scripts. When an agent starts the analyzer as `python .../analyze_repo.py` from inside the target repository, the agent's shell chooses which `python` runs; on Windows `cmd.exe` searches the current directory first. Run agents from a trusted working directory, or use `npx giterview analyze`, which resolves Python safely.
- **Network access for Git URLs.** Cloning and updating a Git URL contacts the remote with your normal Git configuration and credential helpers.
- **Older Git versions.** `GIT_NO_LAZY_FETCH` is ignored by older Git releases; the transport allowlist still blocks lazy fetches there (verified with Git 2.40).

Vulnerabilities in Git, Python, Node.js, or the coding agents themselves are out of scope, but reports about how giterview uses them are welcome.
