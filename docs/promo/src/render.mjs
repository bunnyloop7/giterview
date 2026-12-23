#!/usr/bin/env node

import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SRC = path.dirname(fileURLToPath(import.meta.url));
const PROMO = path.resolve(SRC, "..");
const README_IMAGES = path.resolve(SRC, "..", "..", "images");

const CARDS = [
  ["1", "card-1-hook.png"],
  ["2", "card-2-how-it-works.png"],
  ["3", "card-3-interview.png"],
  ["4", "card-4-grounded.png"],
];
const VIDEO = path.join(PROMO, "giterview-demo.mp4");
const GIF = path.join(README_IMAGES, "demo.gif");
const GIF_FROM = 6.55;
const GIF_TO = 29.85;

function parseArgs(argv) {
  const opts = { only: null, fps: 30, stills: null, chrome: process.env.CHROME_PATH || null, ffmpeg: process.env.FFMPEG || "ffmpeg" };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--only") opts.only = argv[++i];
    else if (a === "--fps") opts.fps = Number(argv[++i]);
    else if (a === "--stills") opts.stills = argv[++i].split(",").map(Number);
    else if (a === "--chrome") opts.chrome = argv[++i];
    else if (a === "--ffmpeg") opts.ffmpeg = argv[++i];
    else throw new Error(`Unknown argument: ${a}`);
  }
  if (opts.only && !["cards", "video", "gif"].includes(opts.only)) throw new Error("--only must be cards, video, or gif");
  if (!(opts.fps > 0 && opts.fps <= 60)) throw new Error("--fps must be between 1 and 60");
  return opts;
}

function findChrome(explicit) {
  const candidates = explicit
    ? [explicit]
    : process.platform === "win32"
      ? [
          "C:/Program Files/Google/Chrome/Application/chrome.exe",
          "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
          path.join(process.env.LOCALAPPDATA || "", "Google/Chrome/Application/chrome.exe"),
        ]
      : process.platform === "darwin"
        ? ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium"]
        : ["/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser"];
  const found = candidates.find((p) => p && fs.existsSync(p));
  if (!found) throw new Error("Chrome/Chromium not found; pass --chrome <path> or set CHROME_PATH.");
  return found;
}

function serve() {
  const types = { ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".png": "image/png", ".svg": "image/svg+xml" };
  const server = http.createServer((req, res) => {
    const rel = decodeURIComponent(new URL(req.url, "http://x").pathname).replace(/^\/+/, "");
    const file = path.resolve(SRC, rel);
    if (!file.startsWith(SRC + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      res.writeHead(404).end();
      return;
    }
    res.writeHead(200, { "Content-Type": types[path.extname(file)] || "application/octet-stream" });
    fs.createReadStream(file).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

class Cdp {
  constructor(url) {
    this.ws = new WebSocket(url);
    this.seq = 0;
    this.pending = new Map();
    this.waiters = [];
    this.ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id) {
        const p = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) p.reject(new Error(`${p.method}: ${msg.error.message}`));
        else p.resolve(msg.result);
      } else {
        this.waiters = this.waiters.filter((w) => (w.method === msg.method ? (w.resolve(msg.params), false) : true));
      }
    };
  }
  open() {
    return new Promise((resolve, reject) => {
      this.ws.onopen = resolve;
      this.ws.onerror = () => reject(new Error("CDP WebSocket failed to open"));
    });
  }
  send(method, params = {}) {
    const id = ++this.seq;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject, method }));
  }
  once(method) {
    return new Promise((resolve) => this.waiters.push({ method, resolve }));
  }
  close() {
    this.ws.close();
  }
}

async function launchChrome(chromePath) {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "giterview-promo-"));
  const proc = spawn(
    chromePath,
    [
      "--headless=new",
      "--remote-debugging-port=0",
      `--user-data-dir=${profile}`,
      "--no-first-run",
      "--no-default-browser-check",
      "--hide-scrollbars",
      "--mute-audio",
      "--force-color-profile=srgb",
      "about:blank",
    ],
    { stdio: ["ignore", "ignore", "pipe"] },
  );
  const browserWs = await new Promise((resolve, reject) => {
    let buf = "";
    const timer = setTimeout(() => reject(new Error("Chrome did not start within 30 s")), 30000);
    proc.stderr.on("data", (d) => {
      buf += d.toString();
      const m = buf.match(/DevTools listening on (ws:\/\/\S+)/);
      if (m) {
        clearTimeout(timer);
        resolve(m[1]);
      }
    });
    proc.on("exit", (code) => reject(new Error(`Chrome exited early (code ${code})`)));
  });
  const port = new URL(browserWs).port;
  const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
  const cdp = new Cdp(target.webSocketDebuggerUrl);
  await cdp.open();
  await cdp.send("Page.enable");
  const shutdown = async () => {
    cdp.close();
    proc.kill();
    await new Promise((r) => (proc.exitCode !== null ? r() : proc.once("exit", r)));
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  };
  return { cdp, shutdown };
}

async function evaluate(cdp, expression, timeoutMs = 60000) {
  let timer;
  const res = await Promise.race([
    cdp.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }),
    new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(`Timed out after ${timeoutMs} ms: ${expression}`)), timeoutMs);
    }),
  ]).finally(() => clearTimeout(timer));
  if (res.exceptionDetails) {
    const ex = res.exceptionDetails;
    throw new Error(`Page error: ${(ex.exception && ex.exception.description) || ex.text}`);
  }
  return res.result.value;
}

async function open(cdp, url, width, height) {
  await cdp.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  const loaded = cdp.once("Page.loadEventFired");
  await cdp.send("Page.navigate", { url });
  await loaded;
  await evaluate(cdp, "document.fonts.ready.then(() => true)");
  await evaluate(cdp, "window.promoPrepare()");
}

async function shot(cdp) {
  const { data } = await cdp.send("Page.captureScreenshot", { format: "png", optimizeForSpeed: true });
  return Buffer.from(data, "base64");
}

function run(cmd, args) {
  return new Promise((resolve, reject) => {
    const p = spawn(cmd, args, { stdio: ["ignore", "inherit", "inherit"] });
    p.on("error", reject);
    p.on("exit", (code) => (code === 0 ? resolve() : reject(new Error(`${cmd} exited with code ${code}`))));
  });
}

async function renderCards(cdp, base) {
  for (const [id, name] of CARDS) {
    await open(cdp, `${base}/cards.html?card=${id}`, 1600, 900);
    const out = path.join(PROMO, name);
    fs.writeFileSync(out, await shot(cdp));
    console.log(`card  ${path.relative(process.cwd(), out)}`);
  }
}

async function renderVideo(cdp, base, opts) {
  await open(cdp, `${base}/demo.html?render`, 1920, 1080);
  const duration = await evaluate(cdp, "window.promoDuration");
  const frames = Math.round(duration * opts.fps);
  const tmp = `${VIDEO}.tmp.mp4`;
  const ff = spawn(
    opts.ffmpeg,
    ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(opts.fps), "-i", "-",
     "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp],
    { stdio: ["pipe", "inherit", "inherit"] },
  );
  const done = new Promise((resolve, reject) => {
    ff.on("error", reject);
    ff.on("exit", (code) => (code === 0 ? resolve() : reject(new Error(`ffmpeg exited with code ${code}`))));
  });
  const started = Date.now();
  for (let f = 0; f < frames; f++) {
    await evaluate(cdp, `window.renderAt(${(f / opts.fps).toFixed(5)})`);
    const png = await shot(cdp);
    if (!ff.stdin.write(png)) await new Promise((r) => ff.stdin.once("drain", r));
    if (f % (opts.fps * 5) === 0) console.log(`video frame ${f}/${frames} (${((Date.now() - started) / 1000).toFixed(0)} s)`);
  }
  ff.stdin.end();
  await done;
  fs.renameSync(tmp, VIDEO);
  console.log(`video ${path.relative(process.cwd(), VIDEO)} (${frames} frames, ${duration} s)`);
}

async function renderStills(cdp, base, times) {
  await open(cdp, `${base}/demo.html?render`, 1920, 1080);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "giterview-stills-"));
  for (const t of times) {
    await evaluate(cdp, `window.renderAt(${t})`);
    const out = path.join(dir, `t${String(t).replace(".", "_")}.png`);
    fs.writeFileSync(out, await shot(cdp));
    console.log(`still ${out}`);
  }
}

async function renderGif(opts) {
  if (!fs.existsSync(VIDEO)) throw new Error(`Render the video first: ${VIDEO}`);
  const tmp = `${GIF}.tmp.gif`;
  const filter =
    "fps=10,scale=960:-1:flags=lanczos,split[a][b];" +
    "[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle";
  await run(opts.ffmpeg, [
    "-y", "-loglevel", "error", "-ss", String(GIF_FROM), "-to", String(GIF_TO), "-i", VIDEO,
    "-vf", filter, "-loop", "0", "-f", "gif", tmp,
  ]);
  fs.renameSync(tmp, GIF);
  console.log(`gif   ${path.relative(process.cwd(), GIF)} (${(fs.statSync(GIF).size / 1048576).toFixed(2)} MB)`);
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const want = (k) => !opts.stills && (!opts.only || opts.only === k);
  if (opts.stills || want("cards") || want("video")) {
    const server = await serve();
    const base = `http://127.0.0.1:${server.address().port}`;
    const { cdp, shutdown } = await launchChrome(findChrome(opts.chrome));
    try {
      if (opts.stills) await renderStills(cdp, base, opts.stills);
      if (want("cards")) await renderCards(cdp, base);
      if (want("video")) await renderVideo(cdp, base, opts);
    } finally {
      await shutdown();
      server.close();
    }
  }
  if (want("gif")) await renderGif(opts);
}

main().catch((err) => {
  console.error(err.message || err);
  process.exitCode = 1;
});
