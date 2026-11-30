"""Animated active-word .ass subtitle generator from word-level timestamps."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from clipinator.models import ClipSegment, TranscriptFull, WordTimestamp


def _format_ass_time(seconds: float) -> str:
    """Format seconds as H:MM:SS.cc for ASS subtitles."""
    total_cs = max(0, int(round(seconds * 100)))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    """Escape braces and backslashes for ASS dialogue lines."""
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def collect_clip_words(
    transcript: TranscriptFull,
    segments: list[ClipSegment],
    crossfade_sec: float = 0.0,
) -> list[WordTimestamp]:
    """Map word timestamps from source video time into concatenated clip time."""
    mapped: list[WordTimestamp] = []
    timeline_offset = 0.0

    for idx, seg in enumerate(segments):
        seg_dur = seg.end_sec - seg.start_sec
        for t_seg in transcript.segments:
            if t_seg.end < seg.start_sec or t_seg.start > seg.end_sec:
                continue
            for w in t_seg.words:
                mid = 0.5 * (w.start + w.end)
                if seg.start_sec <= mid <= seg.end_sec:
                    rel_start = max(0.0, w.start - seg.start_sec) + timeline_offset
                    rel_end = min(
                        seg_dur,
                        max(rel_start - timeline_offset + 0.04, w.end - seg.start_sec),
                    ) + timeline_offset
                    mapped.append(
                        WordTimestamp(
                            word=w.word,
                            start=round(rel_start, 3),
                            end=round(rel_end, 3),
                            probability=w.probability,
                        )
                    )
        overlap = crossfade_sec if (idx < len(segments) - 1 and crossfade_sec > 0.0) else 0.0
        timeline_offset += max(0.0, seg_dur - overlap)

    mapped.sort(key=lambda w: (w.start, w.end))
    return mapped


def _group_words(
    words: Iterable[WordTimestamp],
    max_words: int = 3,
    max_chars: int = 22,
    max_gap: float = 0.45,
) -> list[list[WordTimestamp]]:
    """Group words into short, punchy caption chunks."""
    groups: list[list[WordTimestamp]] = []
    current: list[WordTimestamp] = []
    current_chars = 0

    for w in words:
        clean = w.word.strip()
        if not clean:
            continue
        gap = (w.start - current[-1].end) if current else 0.0
        would_exceed = (
            len(current) >= max_words
            or (current_chars + len(clean) + 1) > max_chars
            or gap > max_gap
        )
        if current and would_exceed:
            groups.append(current)
            current = []
            current_chars = 0

        current.append(w)
        current_chars += len(clean) + (1 if current_chars > 0 else 0)

        if clean[-1] in ".!?":
            groups.append(current)
            current = []
            current_chars = 0

    if current:
        groups.append(current)
    return groups


def generate_opusclip_ass(
    words: list[WordTimestamp],
    out_path: Path,
    video_format: str = "9:16-blur",
    highlight_color: str = "&H0000FFFF",
    font_name: str = "Arial Black",
) -> Path:
    """Generate a kinetic .ass subtitle file with smooth active-word highlighting."""
    is_vertical = video_format.startswith("9:16")
    play_res_x = 1080 if is_vertical else 1920
    play_res_y = 1920 if is_vertical else 1080
    font_size = 74 if is_vertical else 64
    margin_v = 340 if is_vertical else 90

    header = f"""[Script Info]
Title: Clip-I-Nator Subtitles
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    groups = _group_words(words)
    events: list[str] = []

    for group in groups:
        for active_idx, active_word in enumerate(group):
            w_start = active_word.start
            if active_idx + 1 < len(group):
                w_end = max(active_word.end, group[active_idx + 1].start)
            else:
                w_end = active_word.end
            if w_end <= w_start:
                w_end = w_start + 0.08

            parts: list[str] = []
            for j, w in enumerate(group):
                token = _escape_ass_text(w.word.strip())
                if j == active_idx:
                    parts.append(
                        f"{{\\c&H00FFFFFF\\fscx100\\fscy100\\t(0,65,\\c{highlight_color}\\fscx114\\fscy114)}}{token}{{\\c&H00FFFFFF\\fscx100\\fscy100}}"
                    )
                elif j == active_idx - 1:
                    parts.append(
                        f"{{\\c{highlight_color}\\fscx114\\fscy114\\t(0,65,\\c&H00FFFFFF\\fscx100\\fscy100)}}{token}{{\\c&H00FFFFFF\\fscx100\\fscy100}}"
                    )
                else:
                    parts.append(token)

            line_text = " ".join(parts)
            is_first = active_idx == 0
            is_last = active_idx == len(group) - 1
            if is_first and is_last:
                line_text = "{\\fad(70,60)\\fscx88\\fscy88\\t(0,85,\\fscx100\\fscy100)}" + line_text
            elif is_first:
                line_text = "{\\fad(70,0)\\fscx88\\fscy88\\t(0,85,\\fscx100\\fscy100)}" + line_text
            elif is_last:
                line_text = "{\\fad(0,60)}" + line_text

            events.append(
                f"Dialogue: 0,{_format_ass_time(w_start)},{_format_ass_time(w_end)},Default,,0,0,0,,{line_text}"
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_path
