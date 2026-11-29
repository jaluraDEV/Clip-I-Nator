# Clip-I-Nator — AI Agent Workflow & Operating Guide

`Clip-I-Nator` is a deterministic, 100% local Python CLI for video editing automation — **with zero cloud or LLM APIs**.
**You (the AI coding agent) are the editorial brain:** Clip-I-Nator handles local transcription, audio energy/silence analysis, frame extraction, animated ASS subtitles, and FFmpeg rendering; you read the compact transcripts, inspect snapshots when needed, decide the cuts, write `plan.json`, and run `clip-i-nator render`.

## Setup & Invocation

Run via the local `.venv` (Python 3.12+, `av<19`, bundled NVIDIA CUDA 12 / cuDNN 9 runtime with automatic CPU fallback):

```powershell
# Windows (.venv)
.venv\Scripts\clip-i-nator.exe --help
# or via module:
.venv\Scripts\python.exe -m clipinator.cli --help
```

```bash
# Linux / macOS (or inside activated .venv)
clip-i-nator --help
```

## Standard 4-Step Workflow

### 1. Prepare the Video (`prepare`)

```bash
clip-i-nator prepare "path/to/video.mp4"
```

- Creates `<videoname>_work/` containing:
  - `transcript_compact.txt` — **Read this file completely first!** Format:
    `#001 [00:12.40 - 00:16.85] (PAUSE_BEFORE: 1.2s) (LOUD!) Spoken text...`
  - `transcript_full.json` — Exact word-level timestamps, silence intervals, and loud audio peaks (used for animated subtitles and word-boundary snapping).
- Re-running `prepare` without `--force` loads immediately from cache.
- Omit `--language` (or pass `--language auto`) to auto-detect spoken language, or pass `--language en` / `--language de` to force a language.

### 2. Optional: Visual Check (`snapshot`)

When verifying framing for `9:16-crop` or checking what happens on screen at specific moments:

```bash
clip-i-nator snapshot "path/to/video.mp4" --times "12.5,45.0,120.0"
```

Writes `.jpg` frames to `<videoname>_work/snapshots/`, which you can inspect directly with your file/image reading tool.

### 3. Write `plan.json` & Render Clips (`render`)

Create a UTF-8 `plan.json` matching this schema:

```json
{
  "clips": [
    {
      "id": "clip_01",
      "title": "Opening Hook & Reaction",
      "start_sec": 520.0,
      "end_sec": 556.0,
      "format": "9:16-blur",
      "subs": true
    },
    {
      "id": "clip_02",
      "title": "Best-Of Montage",
      "segments": [
        { "start_sec": 10.0, "end_sec": 18.5 },
        { "start_sec": 42.0, "end_sec": 55.0 }
      ],
      "format": "9:16-crop",
      "crop_x": 0.5,
      "subs": true,
      "crossfade_sec": 0.15
    }
  ]
}
```

Supported formats: `"16:9"`, `"9:16-blur"`, `"9:16-crop"` (`crop_x` from `0.0` left to `1.0` right, default `0.5`).

Then render:

```bash
clip-i-nator render "path/to/video.mp4" --plan "plan.json"
```

Outputs default to `<videoname>_work/clips/<id>.mp4` (plus `<id>.ass` when `"subs": true`). Segment start/end boundaries automatically snap to word boundaries so words are never cut mid-utterance.

### 4. Remove Long Silences (`clean`)

For jump-cut cleanup of an entire video with smooth crossfades:

```bash
clip-i-nator clean "path/to/video.mp4" --min-silence 0.6 --crossfade 0.05
```

## Important Notes

- Always read and write `plan.json` and transcript files using `UTF-8` encoding.
- CUDA libraries (`nvidia/*/bin` in `.venv`) and FFmpeg/FFprobe (`PATH` or Windows WinGet `Gyan.FFmpeg`) are registered automatically at startup.
- If CUDA is unavailable, `faster-whisper` automatically falls back to `cpu` (`int8`).
