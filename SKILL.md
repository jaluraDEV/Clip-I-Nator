---
name: clip-i-nator
description: Deterministic local video CLI (transcription, frame snapshots, kinetic ASS subtitles, 16:9 / 9:16 rendering, silence jump-cut cleaner) designed for quota-based AI coding agents with zero cloud or LLM APIs.
---

# Clip-I-Nator Skill

Use the local `clip-i-nator` CLI (e.g. `.venv\Scripts\clip-i-nator.exe` on Windows or `clip-i-nator` inside an activated `.venv`):

1. **Prepare & Analyze:** `clip-i-nator prepare "<video>"` -> read `<videoname>_work/transcript_compact.txt` completely.
2. **Inspect Visually (optional):** `clip-i-nator snapshot "<video>" --times "10.0,30.0"` -> inspect generated `.jpg` frames to check on-screen action or determine `crop_x`.
3. **Plan & Render:** Write a UTF-8 `plan.json` and run `clip-i-nator render "<video>" --plan plan.json`.
4. **Silence Cleanup:** Run `clip-i-nator clean "<video>"` for automatic jump-cuts with crossfades.

See [AGENTS.md](AGENTS.md) for the full `plan.json` schema and workflow details.
