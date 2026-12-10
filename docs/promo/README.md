# Promo assets

Upload-ready images and video for sharing giterview on X, Reddit, and similar sites. Everything here is rendered from the HTML sources in [`src/`](./src), so it can be regenerated after UI changes.

| File | Format | Use it for |
|---|---|---|
| [`giterview-demo.mp4`](./giterview-demo.mp4) | 1920×1080, 34 s, H.264, silent with captions | Video post on X or Reddit (feeds autoplay muted, so the captions tell the story) |
| [`card-1-hook.png`](./card-1-hook.png) | 1600×900 | First image, or a single-image post |
| [`card-2-how-it-works.png`](./card-2-how-it-works.png) | 1600×900 | Install → ask → practice in 3 steps |
| [`card-3-interview.png`](./card-3-interview.png) | 1600×900 | The real interview UI with numbered callouts |
| [`card-4-grounded.png`](./card-4-grounded.png) | 1600×900 | Why it beats a generic "explain this repo" prompt, plus the call to action |
| [`../images/demo.gif`](../images/demo.gif) | 960 px wide, 10 fps, steps 1–4 of the video (about 23 s) | README preview and places that do not accept video |

For a 4-image post (X allows up to 4 images per post; Reddit galleries take more), use the cards in order 1 → 4.

| Card 1 | Card 2 |
|---|---|
| ![Card 1: Your AI wrote the code. Can you explain it?](./card-1-hook.png) | ![Card 2: how it works in 3 steps](./card-2-how-it-works.png) |
| **Card 3** | **Card 4** |
| ![Card 3: real interview UI with callouts](./card-3-interview.png) | ![Card 4: grounded, not guessed](./card-4-grounded.png) |

## What is real and what is re-created

- **Real:** card 3 and the browser part of the video show the unmodified `--export-html` tour for this repository ([`src/tour-snapshot.html`](./src/tour-snapshot.html), map at commit `7d95a85`, citations Verified PASS). The video only clicks the tour's own buttons and scrolls it.
- **Real:** the terminal lines are what `npx giterview` prints on a fresh install (`[agent] copied: <path>`), with the home directory shown as `~`.
- **Re-created:** the agent chat in the video and the question card on card 1 quote the same map's Question 3; an agent's actual wording depends on the agent and the language you write in.

## Post copy

Adjust the wording to your own voice. Upload the video or images natively instead of only linking them; feeds show native media much larger than link previews.

### X

> Your AI wrote the code. Can you explain it in an interview?
>
> giterview turns any repo into a mock interview: questions from your real code, answers cited to file:line.
>
> npx giterview (free, MIT)
> Claude Code · Codex · Antigravity · OpenCode · Grok Build
>
> https://github.com/bunnyloop7/giterview

277 of 280 characters (links count as 23). Attach `giterview-demo.mp4`, or cards 1–4.

### Reddit

Check each subreddit's self-promotion rules first and use its project or showcase flair. AI-coding communities fit the hook best; career and learning subreddits often restrict tool posts.

**Title:** I made a free, open-source skill that interviews you about your own repo, so you can explain the code your AI wrote

**Body:**

> giterview is an open-source (MIT) skill for Claude Code, Codex, Antigravity, OpenCode, and Grok Build. It is for anyone who ships AI-assisted code and needs to explain it: in interviews, in code reviews, or just to themselves.
>
> - It reads your repo read-only and builds an architecture map where every claim cites a `file:line`, symbol, or commit, then checks those citations.
> - Interview mode asks about a real design decision, hides the answer, adds constraints one at a time, offers a hint or A/B/C choices, and then shows the actual design with its evidence.
> - Four levels: Level 1 explains how your app even runs; Level 4 is senior system-design depth.
> - It can export an offline HTML tour (no tokens, no CDNs).
>
> Try it: `npx giterview`, then ask your agent "Start a giterview interview on this repository."
>
> Repo: https://github.com/bunnyloop7/giterview. Feedback on question quality is very welcome.

Attach `giterview-demo.mp4`, or the four cards as a gallery.

## Regenerate

Requirements: Node.js 22+, Google Chrome or Chromium, and `ffmpeg` on `PATH`. No npm packages are installed.

```bash
node docs/promo/src/render.mjs                    # cards, video, and README GIF
node docs/promo/src/render.mjs --only cards       # or: video, gif
node docs/promo/src/render.mjs --stills 0,17,23.5 # preview single video frames (written to a temp folder)
node docs/promo/src/render.mjs --chrome "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"
```

The renderer serves `src/` on `127.0.0.1`, drives headless Chrome with a throwaway profile, and pipes frames into `ffmpeg`. To preview in a normal browser, serve the folder over HTTP (the tour iframe needs a same-origin page) and open `cards.html` or `demo.html`:

```bash
python -m http.server 8000 --bind 127.0.0.1 --directory docs/promo/src
```

| Source | What it holds |
|---|---|
| [`src/cards.html`](./src/cards.html) | The four cards (`?card=1`…`4` renders one) |
| [`src/demo.html`](./src/demo.html) | The video timeline; `window.renderAt(seconds)` draws any frame |
| [`src/tour-frame.js`](./src/tour-frame.js) | Clicks and scrolls the real tour inside an iframe |
| [`src/promo.css`](./src/promo.css) | Shared colors, type, and components |
| [`src/tour-snapshot.html`](./src/tour-snapshot.html) | Copy of `.giterview/tour.html` exported from this repo |
| [`src/render.mjs`](./src/render.mjs) | Headless renderer (cards, video, GIF, stills) |

To refresh the tour snapshot, export a verified map with `python skills/giterview/scripts/analyze_repo.py . --export-html`, copy `.giterview/tour.html` over `src/tour-snapshot.html`, and check that Question 3 (`data-quiz-id="3"`) is still the one the video and card 3 should show.
