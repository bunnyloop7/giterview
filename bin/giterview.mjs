#!/usr/bin/env node
/**
 * Zero-dependency cross-platform CLI for installing or running giterview.
 *
 * Usage:
 *   npx giterview                         # Install skill to all 5 agents (copy mode)
 *   npx giterview install --agents claude,codex
 *   npx giterview install --all --uninstall
 *   npx giterview analyze [target] [--format json|markdown] [--ensure-exclude]
 *   npx giterview analyze [target] --verify-map [--scope <topic>]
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

function detectLanguage() {
  const candidates = [];
  for (const key of ["GITERVIEW_LANG", "LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"]) {
    const val = (process.env[key] || "").trim();
    if (val) {
      for (const part of val.split(":")) {
        if (part.trim()) candidates.push(part.trim());
      }
    }
  }
  try {
    const resolved = Intl.DateTimeFormat().resolvedOptions().locale;
    if (resolved) candidates.push(resolved);
  } catch {
    // Ignore Intl errors in restricted environments.
  }
  for (const raw of candidates) {
    const lower = raw.toLowerCase().replace(/-/g, "_");
    if (lower === "c" || lower === "posix" || lower.startsWith("c.") || lower.startsWith("posix.")) {
      continue;
    }
    const code = lower.split(".")[0].split("_")[0];
    if (code === "ko" || code === "kor") return "ko";
    if (code === "ja" || code === "jpn") return "ja";
    if (code === "zh" || code === "chi" || code === "zho") return "zh";
    if (code === "es" || code === "spa") return "es";
    if (code === "pt" || code === "por") return "pt";
    if (code === "de" || code === "deu" || code === "ger") return "de";
    if (code === "fr" || code === "fra" || code === "fre") return "fr";
    if (code === "en" || code === "eng") return "en";
  }
  return "en";
}

function printHelp() {
  const version = readVersion();
  const lang = detectLanguage();
  const helpByLang = {
    ko: `giterview v${version} — 크로스 에이전트 저장소 아키텍처 Q&A 및 면접 코치 스킬

사용법:
  giterview [install] [옵션]      코딩 에이전트에 giterview 스킬 설치(또는 제거)
  giterview analyze [인자...]     읽기 전용 저장소 분석기 실행 (Python 3.9+ 필요)
  giterview --version | --help

설치 옵션:
  --all                           기본 5개 에이전트 전체 대상: antigravity, claude, codex, opencode, grok (기본값)
  --agents <목록>                 쉼표로 구분된 대상: antigravity,claude,codex,opencode,grok,agents
  --include-universal             공용 경로(~/.agents/skills/giterview)도 함께 설치
  --link                          복사 대신 심볼릭링크/정션 생성 (기본: 복사, npx 환경에 안전)
  --force                         수정·미인식·신버전 설치본도 강제 교체 (미수정 구버전 복사본은 자동 업그레이드)
  --uninstall                     선택한 에이전트 경로에서 giterview 제거
  --dry-run                       파일 변경 없이 실행 계획만 출력
  --home <경로>                   홈 디렉터리 임시 지정 (테스트용)

에이전트 채팅 예시:
  giterview                                (대상·모드·난이도·문항 수 대화형 선택)
  giterview로 이 저장소 핵심 요약해줘      (핵심 요약 / 구조 정리 모드)
  giterview로 이 저장소 설명해줘           (Q&A 해설 모드)
  giterview로 이 저장소 아키텍처 비평해줘  (구조 비평 모드 — 6축 아키텍처 진단)
  giterview 면접 모드 시작해줘             (인터랙티브 면접 모드)
  giterview 입문 레벨로 내 프로젝트 설명해줘 (난이도 1 입문 · 2 기본 · 3 심화 · 4 전문가)
  giterview https://github.com/owner/repo  (원격 Git 저장소 분석)
  giterview --diff [main..HEAD]            (미커밋 변경분·브랜치/PR diff 설명·면접)
  giterview --refresh                      (캐시 무시 재분석)

CLI 예시:
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude
  npx giterview analyze . --diff main..HEAD
  npx giterview analyze . --export-html
  npx giterview analyze . --verify-map`,

    ja: `giterview v${version} — クロスエージェント対応リポジトリ設計 Q&A・面接コーチスキル

使い方:
  giterview [install] [オプション]  コーディングエージェントへ giterview スキルをインストール／削除
  giterview analyze [引数...]       読み取り専用リポジトリ解析ツールを実行 (Python 3.9+ 必須)
  giterview --version | --help

インストールオプション:
  --all                           主要5エージェントすべてを対象: antigravity, claude, codex, opencode, grok (既定)
  --agents <一覧>                 カンマ区切りで指定: antigravity,claude,codex,opencode,grok,agents
  --include-universal             共通パス (~/.agents/skills/giterview) も対象に含める
  --link                          コピーの代わりにシンボリックリンク／ジャンクションを作成 (既定: コピー)
  --force                         変更済み・不明なインストールも強制置換 (未変更の旧版コピーは自動更新)
  --uninstall                     選択したエージェントから giterview を削除
  --dry-run                       ファイルを変更せず実行予定のみ表示
  --home <パス>                   ホームディレクトリを上書き (テスト用)

エージェントチャット例:
  giterview                                (対象・モード・難易度・問題数を対話形式で選択)
  giterview でこのリポジトリを要約して     (概要・要点まとめモード)
  giterview でこのリポジトリを説明して     (Q&A 解説モード)
  giterview でこのリポジトリを構造批評して (アーキテクチャ批評モード — 6軸構造診断)
  giterview 面接モードを始めて             (対話型面接モード)
  giterview 入門レベルで私のプロジェクトを説明して (難易度 1 入門・2 基本・3 応用・4 専門家)
  giterview https://github.com/owner/repo  (リモート Git リポジトリ解析)
  giterview --diff [main..HEAD]            (未コミット変更・ブランチ/PR 差分の解説・面接)
  giterview --refresh                      (キャッシュを無視して再分析)

CLI 例:
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude
  npx giterview analyze . --diff main..HEAD
  npx giterview analyze . --export-html
  npx giterview analyze . --verify-map`,

    zh: `giterview v${version} — 跨代理代码仓库架构 Q&A 与互动面试教练技能

用法:
  giterview [install] [选项]      向编程代理安装（或卸载）giterview 技能
  giterview analyze [参数...]     运行只读仓库分析器（需要 Python 3.9+）
  giterview --version | --help

安装选项:
  --all                           目标为全部 5 个代理: antigravity, claude, codex, opencode, grok（默认）
  --agents <列表>                 逗号分隔的目标: antigravity,claude,codex,opencode,grok,agents
  --include-universal             同时安装到通用路径 ~/.agents/skills/giterview
  --link                          创建符号链接/联接而非复制（默认: 复制，适用于 npx）
  --force                         强制覆盖已修改或未识别的安装（未修改的旧版副本会自动升级）
  --uninstall                     从选定的代理路径移除 giterview
  --dry-run                       仅打印计划操作，不修改文件
  --home <路径>                   覆盖主目录路径（用于测试）

代理对话示例:
  giterview                                （交互式选择目标、模式、难度与题数）
  用 giterview 总结这个仓库的核心结构      （核心概览 / 结构总结模式）
  用 giterview 讲解这个仓库的架构          （Q&A 讲解模式）
  用 giterview 评析这个仓库的架构          （架构评析模式 — 6 维结构诊断）
  用 giterview 开始面试模式                （互动面试模式）
  用 giterview 入门级讲解我的项目怎么运行  （难度 1 入门 · 2 基础 · 3 深入 · 4 专家）
  giterview https://github.com/owner/repo  （分析远程 Git 仓库）
  giterview --diff [main..HEAD]            （未提交改动或分支/PR 差异讲解与面试）
  giterview --refresh                      （忽略缓存重新分析）

CLI 示例:
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude
  npx giterview analyze . --diff main..HEAD
  npx giterview analyze . --export-html
  npx giterview analyze . --verify-map`,

    es: `giterview v${version} — Skill multi-agente de resumen, Q&A y entrevistas de arquitectura de repositorios

Uso:
  giterview [install] [opciones]  Instalar (o desinstalar) giterview en agentes de programación
  giterview analyze [args...]     Ejecutar el analizador de solo lectura (requiere Python 3.9+)
  giterview --version | --help

Opciones de instalación:
  --all                           Todos los 5 agentes: antigravity, claude, codex, opencode, grok (por defecto)
  --agents <lista>                Destinos separados por comas: antigravity,claude,codex,opencode,grok,agents
  --include-universal             Incluir también ~/.agents/skills/giterview
  --link                          Crear enlace simbólico/junction en lugar de copiar (por defecto: copiar)
  --force                         Reemplazar instalaciones modificadas o desconocidas (las copias sin cambios se actualizan solas)
  --uninstall                     Eliminar giterview de los agentes seleccionados
  --dry-run                       Mostrar acciones previstas sin modificar archivos
  --home <ruta>                   Sobrescribir el directorio home (para pruebas)

Ejemplos en el chat del agente:
  giterview                                (Selector interactivo de destino, modo, nivel y cantidad)
  Resume este repo con giterview           (Modo Resumen / Conceptos clave)
  Explica este repo con giterview          (Modo Q&A)
  Haz una crítica de arquitectura con giterview (Modo Crítica de arquitectura — 6 ejes)
  Inicia una entrevista con giterview      (Modo Entrevista interactiva)
  Explica cómo funciona mi proyecto con giterview nivel 1 (Niveles: 1 principiante · 2 básico · 3 avanzado · 4 experto)
  giterview https://github.com/owner/repo  (Analizar repositorio Git remoto)
  giterview --diff [main..HEAD]            (Explicar o practicar sobre cambios sin commit / diff de rama)
  giterview --refresh                      (Reconstruir caché ignorando map.md)

Ejemplos de CLI:
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude
  npx giterview analyze . --diff main..HEAD
  npx giterview analyze . --export-html
  npx giterview analyze . --verify-map`,

    pt: `giterview v${version} — Skill multi-agente de resumo, Q&A e entrevistas de arquitetura de repositórios

Uso:
  giterview [install] [opções]    Instalar (ou desinstalar) giterview nos agentes de código
  giterview analyze [args...]     Executar o analisador somente leitura (requer Python 3.9+)
  giterview --version | --help

Opções de instalação:
  --all                           Todos os 5 agentes: antigravity, claude, codex, opencode, grok (padrão)
  --agents <lista>                Destinos separados por vírgula: antigravity,claude,codex,opencode,grok,agents
  --include-universal             Incluir também ~/.agents/skills/giterview
  --link                          Criar link simbólico/junction em vez de copiar (padrão: copiar)
  --force                         Substituir instalações modificadas ou desconhecidas (cópias intactas atualizam automaticamente)
  --uninstall                     Remover giterview dos agentes selecionados
  --dry-run                       Mostrar ações planejadas sem alterar arquivos
  --home <caminho>                Substituir diretório home (para testes)

Exemplos no chat do agente:
  giterview                                (Seletor interativo de alvo, modo, nível e quantidade)
  Resuma este repo com giterview           (Modo Resumo / Conceitos principais)
  Explique este repo com giterview         (Modo Q&A)
  Faça uma crítica de arquitetura com giterview (Modo Crítica de arquitetura — 6 eixos)
  Inicie uma entrevista com giterview      (Modo Entrevista interativa)
  Explique como meu projeto funciona com giterview nível 1 (Níveis: 1 iniciante · 2 básico · 3 avançado · 4 especialista)
  giterview https://github.com/owner/repo  (Analisar repositório Git remoto)
  giterview --diff [main..HEAD]            (Explicar ou praticar sobre alterações locais / diff de branch)
  giterview --refresh                      (Recriar cache ignorando map.md)

Exemplos de CLI:
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude
  npx giterview analyze . --diff main..HEAD
  npx giterview analyze . --export-html
  npx giterview analyze . --verify-map`,

    de: `giterview v${version} — Agentenübergreifender Skill für Architektur-Überblick, Q&A und Interviews

Verwendung:
  giterview [install] [Optionen]  giterview in Coding-Agenten installieren (oder deinstallieren)
  giterview analyze [Args...]     Schreibgeschützten Repo-Analyzer ausführen (Python 3.9+ erforderlich)
  giterview --version | --help

Installationsoptionen:
  --all                           Alle 5 Agenten: antigravity, claude, codex, opencode, grok (Standard)
  --agents <Liste>                Kommagetrennte Ziele: antigravity,claude,codex,opencode,grok,agents
  --include-universal             Auch ~/.agents/skills/giterview einbeziehen
  --link                          Symlink/Junction statt Kopie erstellen (Standard: Kopie)
  --force                         Geänderte oder unbekannte Installationen überschreiben (unveränderte Kopien werden automatisch aktualisiert)
  --uninstall                     giterview aus den gewählten Agenten entfernen
  --dry-run                       Geplante Aktionen ohne Dateiänderungen anzeigen
  --home <Pfad>                   Home-Verzeichnis überschreiben (für Tests)

Beispiele im Agenten-Chat:
  giterview                                (Interaktive Auswahl von Ziel, Modus, Stufe & Anzahl)
  Fasse dieses Repo mit giterview zusammen (Überblick- / Konzept-Modus)
  Erkläre dieses Repo mit giterview        (Q&A-Erklärungsmodus)
  Erstelle eine Architekturkritik mit giterview (Architekturkritik-Modus — 6 Achsen)
  Starte ein giterview Interview           (Interaktiver Interview-Modus)
  Erkläre mit giterview Stufe 1, wie mein Projekt läuft (Stufen: 1 Einsteiger · 2 Grundlagen · 3 Vertiefung · 4 Experte)
  giterview https://github.com/owner/repo  (Remote-Git-Repository analysieren)
  giterview --diff [main..HEAD]            (Lokale Änderungen oder Branch-/PR-Diff erklären & abfragen)
  giterview --refresh                      (Cache ohne map.md neu erstellen)

CLI-Beispiele:
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude
  npx giterview analyze . --diff main..HEAD
  npx giterview analyze . --export-html
  npx giterview analyze . --verify-map`,

    fr: `giterview v${version} — Skill multi-agent de synthèse, Q&A et entretien d'architecture de dépôts

Utilisation :
  giterview [install] [options]   Installer (ou désinstaller) giterview dans les agents de code
  giterview analyze [args...]     Exécuter l'analyseur en lecture seule (Python 3.9+ requis)
  giterview --version | --help

Options d'installation :
  --all                           Les 5 agents : antigravity, claude, codex, opencode, grok (par défaut)
  --agents <liste>                Cibles séparées par des virgules : antigravity,claude,codex,opencode,grok,agents
  --include-universal             Inclure aussi ~/.agents/skills/giterview
  --link                          Créer un lien symbolique/junction au lieu de copier (par défaut : copier)
  --force                         Remplacer les installations modifiées ou inconnues (les copies intactes sont mises à jour automatiquement)
  --uninstall                     Supprimer giterview des agents sélectionnés
  --dry-run                       Afficher les actions prévues sans modifier les fichiers
  --home <chemin>                 Remplacer le répertoire home (pour les tests)

Exemples dans le chat de l'agent :
  giterview                                (Sélecteur interactif de cible, mode, niveau et nombre)
  Résume ce dépôt avec giterview           (Mode Vue d'ensemble / Synthèse)
  Explique ce dépôt avec giterview         (Mode Q&A)
  Fais une critique d'architecture avec giterview (Mode Critique d'architecture — 6 axes)
  Lance un entretien avec giterview        (Mode Entretien interactif)
  Explique comment mon projet fonctionne avec giterview niveau 1 (Niveaux : 1 débutant · 2 base · 3 avancé · 4 expert)
  giterview https://github.com/owner/repo  (Analyser un dépôt Git distant)
  giterview --diff [main..HEAD]            (Expliquer ou réviser les modifications locales / diff de branche)
  giterview --refresh                      (Reconstruire le cache sans map.md)

Exemples CLI :
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude
  npx giterview analyze . --diff main..HEAD
  npx giterview analyze . --export-html
  npx giterview analyze . --verify-map`,

    en: `giterview v${version} — Cross-agent repository architecture Q&A & interview skill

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

Agent Chat Examples:
  giterview                                (Interactive target, mode, level & count chooser)
  Summarize this repo with giterview       (Overview / Summary mode)
  Use giterview on this repository         (Q&A Explanation mode)
  Critique this repo's architecture with giterview (Architectural Critique mode — 6-axis rubric)
  Start a giterview interview              (Interactive Interview mode)
  Explain how my project runs with giterview level 1 (Levels: 1 beginner · 2 basic · 3 in-depth · 4 expert)
  giterview https://github.com/owner/repo  (Analyze remote Git repository)
  giterview --diff [main..HEAD]            (Explain or quiz uncommitted edits / branch diff)
  giterview --refresh                      (Rebuild cache ignoring map.md)

CLI Examples:
  npx giterview
  npx giterview install --agents claude,codex,opencode --force
  npx giterview analyze . --ensure-exclude
  npx giterview analyze . --diff main..HEAD
  npx giterview analyze . --export-html
  npx giterview analyze . --verify-map`,
  };
  console.log(helpByLang[lang] || helpByLang.en);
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
