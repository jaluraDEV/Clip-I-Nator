<p align="center">
  <img src="assets/logo.png" alt="Clip-I-Nator Logo" width="220">
</p>

<h1 align="center">Clip-I-Nator</h1>

<p align="center">
  <strong>Turn long-form streams, podcasts, and videos into ready-to-post YouTube Shorts, Instagram Reels, TikToks, and highlight clips — orchestrated by your AI coding agent's existing subscription quota instead of extra API keys or cloud video tools.</strong>
</p>

<p align="center">
  <em>"Behold—my latest masterpiece, the <strong>Clip-I-Nator</strong>! While everyone else pays twice—once for their coding assistant and again for overpriced clipping APIs—this diabolical contraption lets your own coding agent scan compact transcripts, pick the sharpest Shorts &amp; Reels hooks, and let your local GPU/FFmpeg do all the heavy lifting! (Self-destruct button intentionally omitted.)"</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Made%20For-Shorts%20%E2%80%A2%20Reels%20%E2%80%A2%20TikTok-B6F729?labelColor=0D1117" alt="Made for Shorts, Reels & TikTok">
  <img src="https://img.shields.io/badge/Brain-Quota%20AI%20%2F%20Zero%20API%20Keys-8342FE?labelColor=0D1117" alt="Quota AI Agents - Zero Extra API Keys">
  <img src="https://img.shields.io/badge/Media%20Engine-Local%20FFmpeg%20%2B%20faster--whisper-76B900?labelColor=0D1117" alt="Local FFmpeg + faster-whisper">
  <img src="https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?logo=python&logoColor=white" alt="Python 3.12 | 3.13">
  <img src="https://img.shields.io/badge/License-MIT-green" alt="MIT License">
</p>

---

## What Is Clip-I-Nator?

**Clip-I-Nator** is a **Long-Form-to-Short-Form video clipping CLI** built specifically to be driven by **AI coding agents** like **Antigravity**, **Claude Code**, **OpenAI Codex CLI**, **Cursor**, or **Gemini CLI**.

Drop in a 2-hour Twitch VOD, YouTube recording, podcast, or interview, tell your coding agent what kind of clips you want, and let it automatically find the strongest hooks, frame vertical `9:16` layouts, add kinetic active-word captions, and render finished **YouTube Shorts**, **Instagram Reels**, **TikToks**, or **16:9** highlight montages.

---

## How "Quota AI" Works (And Why It's *Not* 100% Local)

Most AI clip generators fall into one of two traps:
1. They lock you into **paid cloud clipping subscriptions** and force you to upload huge raw videos to third-party servers.
2. They ask you to plug in **separate pay-per-token OpenAI/Anthropic/Gemini API keys**, making you pay extra API bills on top of the coding assistant subscription you already pay for.

**Clip-I-Nator splits the job cleanly in two:**

| Part of the Workflow | Where It Runs | What Happens |
| --- | --- | --- |
| **1. Heavy Media Processing** | **Locally on your PC** | `faster-whisper` transcription (word-level timestamps), silence & audio peak detection, `.jpg` snapshot extraction, `9:16` reframing/blurring, kinetic `.ass` subtitle burn-in, and all `FFmpeg` rendering. **Your raw video files never leave your disk.** |
| **2. Editorial Brain** | **Inside your AI coding agent** | Your coding agent reads the tiny `transcript_compact.txt` (and optional `.jpg` snapshots), decides which hooks/topics make great Shorts or Reels, chooses `crop_x` framing, writes `plan.json`, and executes `clip-i-nator render`. |

> **Full Transparency — Not 100% Offline/Local:**
> Clip-I-Nator itself contains **zero LLM SDKs, zero SaaS clipping APIs, and zero API keys to configure**, and **never uploads your raw video footage**.
> However, when you operate it with a cloud-backed coding agent (like Claude Code, Codex CLI, Antigravity, Gemini CLI, or Cursor), **the compact text transcript (`transcript_compact.txt`) and any snapshot `.jpg` frames you have the agent inspect are sent to your coding agent's model** — just like source code or screenshots in your normal coding workflow.
> That's the core idea behind **Quota AI ("Kontingent-KI")**: instead of paying extra token or SaaS bills, you reuse the **existing message/usage quota** of the coding assistant you already have (or run everything 100% offline if you pair it with a local LLM agent).

---

## Long-Form to Shorts & Reels Workflow

```mermaid
flowchart LR
    A["Long-Form Video (.mp4 / .mkv / VOD / Podcast)"] -->|"1. Local: clip-i-nator prepare"| B["transcript_compact.txt + transcript_full.json"]
    A -->|"2. Local (optional): clip-i-nator snapshot"| C["Frame JPGs for visual 9:16 framing"]
    B --> D["Your Quota AI Coding Agent<br/>(Antigravity / Claude Code / Codex / Cursor / Gemini CLI)"]
    C --> D
    D -->|"3. Agent writes declarative plan.json"| E["plan.json"]
    E -->|"4. Local: clip-i-nator render"| F["Ready-to-Post 9:16 Shorts / Reels / TikToks<br/>+ Active-Word Subtitles & 16:9 Clips"]
```

1. **Prepare locally (`prepare`):** Runs local `ffprobe`, `silencedetect`, loudness peak analysis, and `faster-whisper` word-level transcription, caching everything in `<videoname>_work/`. A huge video becomes a super-compact, token-friendly `transcript_compact.txt` tagged with `(PAUSE_BEFORE: Xs)` and `(LOUD!)` reaction markers.
2. **Inspect framing if needed (`snapshot`):** Extracts `.jpg` previews at exact timestamps so multimodal coding agents can see whether a speaker or gameplay HUD sits on the left, center, or right (`crop_x`) before cutting vertical `9:16-crop` Shorts/Reels.
3. **Select hooks & render (`render`):** Your coding agent reads the transcript under its existing quota, picks viral hooks, funny reactions, or coherent mini-stories, saves `plan.json`, and runs `clip-i-nator render`. Cuts automatically snap to word boundaries so sentences never get clipped mid-word.
4. **Bonus: Jump-cut cleaner (`clean`):** Strips dead air and long speech pauses across an entire recording with smooth audio/video crossfades—great for talking-head YouTube videos or pre-cleaning raw streams.

---

## Features Built for Short-Form & Highlights

- **3 Social & Highlight Formats:**
  - `9:16-blur` — Vertical `1080x1920` (YouTube Shorts, Reels, TikTok) with a blurred full-height background and centered foreground — ideal for gaming streams, screen recordings, and 16:9 footage with side HUDs.
  - `9:16-crop` — Vertical `1080x1920` zoomed/cropped horizontally with configurable `crop_x` (`0.0` left to `1.0` right) — ideal for podcasts, facecam reactions, and talking heads.
  - `16:9` — Full HD `1920x1080` landscape highlights for YouTube videos or social reposts.
- **Kinetic Active-Word Subtitles:** Generates styled `.ass` subtitles with smooth phrase pop-in and animated word-by-word highlight color (`highlight_color`) + bounce scale burned directly into the clip (`"subs": true`).
- **Multi-Segment Montages & Crossfades:** Combine multiple moments from across a long stream into one punchy Short/Reel (`segments` array) stitched with smooth `xfade` / `acrossfade` transitions.
- **Word-Boundary Cut Snapping:** Automatically nudges segment start/end points using `faster-whisper` word timestamps so cuts never chop off half a word.
- **Context-Friendly Agent Transcript (`transcript_compact.txt`):** Condenses hours of speech into compact single-line segments annotated with `(PAUSE_BEFORE: Xs)` and `(LOUD!)` so your coding agent uses minimal context/quota while spotting comedic pauses and high-energy peaks fast.
- **Automatic CUDA 12 / cuDNN 9 + CPU Fallback:** Bundles CUDA runtime libs on Windows/Linux for fast `float16` transcription on NVIDIA GPUs and cleanly falls back to `cpu` (`int8`) when no GPU is present.
- **Smart Caching:** Re-running `prepare` loads cached analysis instantly from `<videoname>_work/` unless `--force` is passed.

---

## Installation

### Prerequisites

- **Python 3.12 or 3.13** (`>=3.12,<3.14`)
- **FFmpeg & FFprobe** on `PATH` (on Windows, Clip-I-Nator also automatically detects WinGet `Gyan.FFmpeg` installations)
- *(Optional)* **NVIDIA GPU** for fast `float16` transcription (`nvidia-cublas-cu12`, `nvidia-cuda-runtime-cu12`, `nvidia-cudnn-cu12` are installed automatically on Windows/Linux; CPU `int8` fallback works out of the box)

### Quick Setup with `uv` (Recommended)

```bash
git clone https://github.com/jaluraDEV/Clip-I-Nator.git
cd Clip-I-Nator

uv venv --python 3.12
uv pip install -e .
```

### Or with Standard `pip`

```bash
git clone https://github.com/jaluraDEV/Clip-I-Nator.git
cd Clip-I-Nator

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -e .
```

Verify the CLI works:

```bash
# Windows:
.venv\Scripts\clip-i-nator.exe --help
# Linux / macOS (or inside an activated venv):
clip-i-nator --help
```

> **Note on Whisper Model Weights:** By default, `prepare` uses `faster-whisper` model `large-v3-turbo`. On first run, `faster-whisper` downloads the weights once into your local HuggingFace cache (`~/.cache/huggingface`). You can pass smaller/faster models anytime via `--model` (e.g., `--model medium`, `--model small`, `--model base`).

---

## Turning Long-Form Videos into Shorts & Reels with Your Agent

This repo comes with agent instructions ready out of the box:

- **[`AGENTS.md`](AGENTS.md)** — Automatically picked up by **OpenAI Codex CLI**, **Antigravity**, and compatible workspace agents.
- **[`SKILL.md`](SKILL.md)** — Portable Agent Skill card for **Antigravity**, **Claude Code**, **Cursor**, and skill-aware coding agents.

### Example Prompts to Give Your Coding Agent

Drop your long recording anywhere locally (video files and `*_work/` directories are gitignored by default) and prompt your agent using its normal subscription quota:

- **YouTube Shorts / Reels / TikTok Batch from a Stream VOD:**
  *"Run `clip-i-nator prepare` on `vod.mp4`, read `vod_work/transcript_compact.txt`, and pull the 5 strongest 20–45s moments for YouTube Shorts and Instagram Reels. Use `snapshot` to check if the facecam or subject is centered, write `plan.json` (`9:16-blur` or `9:16-crop` with `"subs": true`), and render them."*
- **Podcast / Interview Highlight Montage:**
  *"Create a tight 45-second Reels montage from `podcast_ep12.mp4` combining the top 3 punchy moments about AI agents. Inspect snapshots to pick the right `crop_x` for the active speaker in `9:16-crop`, enable subtitles, and render."*
- **Pause-Free YouTube Talking-Head Cut:**
  *"Run `clip-i-nator clean` on `raw_tutorial.mp4` with `--min-silence 0.6 --crossfade 0.05` to remove dead air before I edit."*

---

## CLI Reference

### 1. `prepare` — Local Transcription & Audio Peak Analysis

```bash
clip-i-nator prepare path/to/video.mp4
```

Options:
- `--out`, `-o` — Custom working directory (default: `<videoname>_work/`)
- `--model`, `-m` — `faster-whisper` model name (default: `large-v3-turbo`)
- `--language`, `-l` — ISO language code such as `en`, `de`, `ja` (omit or pass `auto` to auto-detect)
- `--force`, `-f` — Ignore cached files and re-run analysis

Outputs in `<videoname>_work/`:
- `transcript_compact.txt` — Tiny, agent-optimized timeline:
  ```text
  # VIDEO: stream.mp4 | DURATION: 22:45.10 (1365.10s) | 1920x1080 @ 60.0fps | LANG: en | MODEL: large-v3-turbo (cuda/float16)
  # SEGMENTS: 359 | SILENCES: 219 | LOUD PEAKS: 14

  #001 [00:02.40 - 00:06.15] (PAUSE_BEFORE: 1.8s) Okay, let's see what happens when I press this button...
  #002 [00:06.20 - 00:09.85] (LOUD!) WAIT NO—IT ACTUALLY WORKED?!
  ```
- `transcript_full.json` — Exact word-level timestamps, silence intervals, loud peaks, and video metadata.

### 2. `snapshot` — Extract Frame Previews for Framing & Visual Checks

```bash
clip-i-nator snapshot path/to/video.mp4 --times "12.5,45.0,120.0"
```

Saves `.jpg` frames to `<videoname>_work/snapshots/` so your multimodal coding agent can check on-screen visuals or align `crop_x` for `9:16-crop` Shorts/Reels.

### 3. `render` — Render Shorts, Reels & Highlight Clips from `plan.json`

```bash
clip-i-nator render path/to/video.mp4 --plan plan.json
```

Options:
- `--out`, `-o` — Output folder (default: `<videoname>_work/clips/`)
- `--work-dir`, `-w` — Working directory containing `transcript_full.json` (used for word snapping and required for `"subs": true`)

#### `plan.json` Schema (UTF-8)

See [`examples/plan.example.json`](examples/plan.example.json):

```json
{
  "clips": [
    {
      "id": "clip_01_highlight",
      "title": "Opening Hook & Big Reaction",
      "start_sec": 120.5,
      "end_sec": 156.0,
      "format": "9:16-blur",
      "subs": true
    },
    {
      "id": "clip_02_montage",
      "title": "Multi-Segment Montage",
      "segments": [
        { "start_sec": 10.0, "end_sec": 18.5 },
        { "start_sec": 42.0, "end_sec": 55.0 }
      ],
      "format": "9:16-crop",
      "crop_x": 0.5,
      "subs": true,
      "highlight_color": "&H0000FFFF",
      "crossfade_sec": 0.15
    }
  ]
}
```

| Field | Required | Default | Description |
| --- | --- | --- | --- |
| `id` | Yes | — | Output filename stem (`<id>.mp4` and `<id>.ass`) |
| `title` | No | `""` | Descriptive clip title for editorial clarity |
| `start_sec` / `end_sec` | Single clip | — | Start and end time in seconds (when `segments` is omitted) |
| `segments` | Montage | `null` | Array of `{ "start_sec": float, "end_sec": float }` stitched together |
| `format` | No | `"16:9"` | `"16:9"`, `"9:16-blur"`, or `"9:16-crop"` |
| `crop_x` | No | `0.5` | Horizontal crop anchor (`0.0` = left, `0.5` = center, `1.0` = right) for `9:16-crop` |
| `subs` | No | `false` | Burn in animated active-word `.ass` subtitles from `transcript_full.json` |
| `highlight_color` | No | `"&H0000FFFF"` | Active word ASS BGR color (default `#FFFF00` yellow) |
| `crossfade_sec` | No | `0.15` | Transition overlap in seconds between `segments` (`0.0`–`2.0`) |

### 4. `clean` — Silence Jump-Cut Cleaner

```bash
clip-i-nator clean path/to/video.mp4 --min-silence 0.6 --crossfade 0.05
```

Options:
- `--out`, `-o` — Output file (default: `<videoname>_clean.mp4`)
- `--work-dir`, `-w` — Reuse cached silence intervals from `transcript_full.json` if present
- `--silence-thresh` — Silence threshold in dB (default: `-35.0`)
- `--min-silence` — Minimum silence duration in seconds to cut (default: `0.6`)
- `--pad` — Padding around speech in seconds (default: `0.12`)
- `--crossfade` — Crossfade duration between cuts in seconds (default: `0.05`)

---

## Project Structure

```text
Clip-I-Nator/
├── assets/
│   └── logo.png               # Clip-I-Nator project emblem
├── clipinator/
│   ├── __init__.py
│   ├── cli.py                 # Typer CLI commands (prepare, snapshot, render, clean)
│   ├── env.py                 # CUDA DLL registration & FFmpeg/FFprobe discovery
│   ├── models.py              # Pydantic schemas (TranscriptFull, RenderPlan, ClipSpec)
│   ├── render.py              # FFmpeg rendering, snapshots, word snapping, and clean
│   ├── subtitles.py           # Kinetic active-word .ass subtitle generator
│   └── transcribe.py          # ffprobe, silencedetect, audio peaks, faster-whisper
├── examples/
│   └── plan.example.json      # Example render plan
├── tests/
│   └── test_clipinator.py     # Unit and FFmpeg smoke tests
├── AGENTS.md                  # Instructions for AI coding agents
├── SKILL.md                   # Portable Agent Skill definition
├── LICENSE                    # MIT License
└── pyproject.toml             # Package metadata & dependencies
```

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 [jaluraDEV](https://github.com/jaluraDEV).
