"""Transcription, silence detection, audio peak analysis, and caching."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Callable, Iterable, Optional

from clipinator.env import get_ffmpeg, get_ffprobe, setup_cuda_dlls
from clipinator.models import (
    AudioPeak,
    SilenceInterval,
    TranscriptFull,
    TranscriptSegment,
    VideoMetadata,
    WordTimestamp,
)

_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)")


def probe_video(video_path: Path) -> VideoMetadata:
    """Extract duration, resolution, fps, and audio presence via ffprobe."""
    ffprobe = get_ffprobe()
    cmd = [
        str(ffprobe),
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    data = json.loads(res.stdout)
    fmt = data.get("format", {})
    duration = float(fmt.get("duration", 0.0))

    width = 1920
    height = 1080
    fps = 30.0
    has_audio = False

    for stream in data.get("streams", []):
        codec_type = stream.get("codec_type")
        if codec_type == "video" and width == 1920 and height == 1080:
            width = int(stream.get("width", 1920))
            height = int(stream.get("height", 1080))
            r_fps = stream.get("r_frame_rate", "30/1")
            if "/" in r_fps:
                num, den = r_fps.split("/", 1)
                if float(den) > 0:
                    fps = round(float(num) / float(den), 3)
            else:
                fps = float(r_fps)
        elif codec_type == "audio":
            has_audio = True

    return VideoMetadata(
        path=str(video_path.resolve()),
        duration_sec=round(duration, 3),
        width=width,
        height=height,
        fps=fps,
        has_audio=has_audio,
    )


def detect_silences(
    video_path: Path,
    noise_db: float = -35.0,
    min_duration: float = 0.5,
) -> list[SilenceInterval]:
    """Run FFmpeg silencedetect and return silence intervals."""
    ffmpeg = get_ffmpeg()
    cmd = [
        str(ffmpeg),
        "-hide_banner",
        "-nostats",
        "-i",
        str(video_path),
        "-af",
        f"silencedetect=noise={noise_db}dB:d={min_duration}",
        "-vn",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    silences: list[SilenceInterval] = []
    current_start: Optional[float] = None
    for line in res.stderr.splitlines():
        m_start = _SILENCE_START_RE.search(line)
        if m_start:
            current_start = float(m_start.group(1))
            continue
        m_end = _SILENCE_END_RE.search(line)
        if m_end and current_start is not None:
            end_val = float(m_end.group(1))
            dur_val = float(m_end.group(2))
            silences.append(
                SilenceInterval(
                    start=round(current_start, 3),
                    end=round(end_val, 3),
                    duration=round(dur_val, 3),
                )
            )
            current_start = None
    return silences


def _find_peaks_from_rms_windows(
    windows: list[tuple[float, float]],
    window_sec: float = 1.0,
    top_percentile_offset_db: float = 6.0,
) -> list[AudioPeak]:
    """Identify loud audio intervals from (pts_time, rms_db) windows."""
    active_rms = sorted(rms for _, rms in windows if rms > -60.0)
    if not active_rms:
        return []

    p75_idx = int((len(active_rms) - 1) * 0.75)
    baseline_db = active_rms[p75_idx]
    max_rms = active_rms[-1]

    # Compare RMS windows strictly against RMS statistics (avoid Peak-vs-RMS skew)
    loud_threshold = max(baseline_db + top_percentile_offset_db, max_rms - 6.0)
    merge_gap = window_sec * 1.2

    peaks: list[AudioPeak] = []
    for cur_pts, rms in windows:
        if rms >= loud_threshold:
            if peaks and cur_pts - peaks[-1].end <= merge_gap:
                peaks[-1].end = round(cur_pts + window_sec, 3)
                peaks[-1].max_db = round(max(peaks[-1].max_db, rms), 2)
            else:
                peaks.append(
                    AudioPeak(
                        start=round(cur_pts, 3),
                        end=round(cur_pts + window_sec, 3),
                        max_db=round(rms, 2),
                    )
                )
    return peaks


def detect_audio_peaks(
    video_path: Path,
    window_sec: float = 1.0,
    top_percentile_offset_db: float = 6.0,
) -> list[AudioPeak]:
    """Detect loud audio windows (e.g., laughter, shouting) using fixed-window FFmpeg RMS stats."""
    ffmpeg = get_ffmpeg()
    n_samples = max(1024, int(round(48000 * window_sec)))
    filter_graph = (
        f"aresample=48000,asetnsamples=n={n_samples}:p=0,"
        "astats=metadata=1:reset=1,"
        "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-"
    )
    meta_cmd = [
        str(ffmpeg),
        "-hide_banner",
        "-nostats",
        "-i",
        str(video_path),
        "-af",
        filter_graph,
        "-vn",
        "-f",
        "null",
        "-",
    ]
    meta_res = subprocess.run(
        meta_cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    windows: list[tuple[float, float]] = []
    cur_pts: Optional[float] = None
    for line in meta_res.stdout.splitlines():
        line = line.strip()
        if line.startswith("frame:") and "pts_time:" in line:
            try:
                cur_pts = float(line.split("pts_time:")[1].strip().split()[0])
            except (ValueError, IndexError):
                cur_pts = None
        elif "lavfi.astats.Overall.RMS_level=" in line and cur_pts is not None:
            val_str = line.split("=", 1)[1].strip()
            if val_str in ("-inf", "inf", "nan"):
                continue
            try:
                rms = float(val_str)
            except ValueError:
                continue
            windows.append((cur_pts, rms))

    return _find_peaks_from_rms_windows(
        windows,
        window_sec=window_sec,
        top_percentile_offset_db=top_percentile_offset_db,
    )


def _format_ts_compact(seconds: float) -> str:
    """Format seconds as MM:SS.cc (or HH:MM:SS.cc if >= 1 hour)."""
    total_cs = max(0, int(round(seconds * 100)))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}.{cs:02d}"
    return f"{m:02d}:{s:02d}.{cs:02d}"


def build_compact_transcript(transcript: TranscriptFull) -> str:
    """Render transcript_compact.txt optimized for AI agent context windows."""
    lines: list[str] = []
    v = transcript.video
    lines.append(
        f"# VIDEO: {Path(v.path).name} | DURATION: {_format_ts_compact(v.duration_sec)} "
        f"({v.duration_sec:.2f}s) | {v.width}x{v.height} @ {v.fps}fps | "
        f"LANG: {transcript.language} | MODEL: {transcript.model} "
        f"({transcript.device_used}/{transcript.compute_type_used})"
    )
    lines.append(
        f"# SEGMENTS: {len(transcript.segments)} | SILENCES: {len(transcript.silences)} | "
        f"LOUD PEAKS: {len(transcript.audio_peaks)}"
    )
    lines.append("")

    for seg in transcript.segments:
        idx_str = f"#{seg.id:03d}"
        t_range = f"[{_format_ts_compact(seg.start)} - {_format_ts_compact(seg.end)}]"
        tags: list[str] = []
        if seg.pause_before_sec >= 0.5:
            tags.append(f"(PAUSE_BEFORE: {seg.pause_before_sec:.1f}s)")
        if seg.is_loud:
            tags.append("(LOUD!)")
        tag_str = (" " + " ".join(tags)) if tags else ""
        lines.append(f"{idx_str} {t_range}{tag_str} {seg.text.strip()}")

    return "\n".join(lines) + "\n"


def _load_whisper_model(model_name: str) -> tuple[object, str, str]:
    """Load faster-whisper WhisperModel on CUDA float16, with automatic CPU int8 fallback."""
    setup_cuda_dlls()
    from faster_whisper import WhisperModel

    try:
        model = WhisperModel(model_name, device="cuda", compute_type="float16")
        return model, "cuda", "float16"
    except Exception:
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        return model, "cpu", "int8"


def _normalize_transcript_segments(
    raw_segments: Iterable[object],
    peaks: list[AudioPeak],
) -> list[TranscriptSegment]:
    """Sort Whisper segments chronologically, clamp invalid bounds, and attach pauses/peaks."""
    entries: list[tuple[float, float, str, list[WordTimestamp]]] = []
    for seg in raw_segments:
        seg_start = max(0.0, round(float(getattr(seg, "start")), 3))
        seg_end = max(seg_start, round(float(getattr(seg, "end")), 3))
        words: list[WordTimestamp] = []
        for w in getattr(seg, "words", None) or []:
            w_start = max(0.0, round(float(getattr(w, "start")), 3))
            w_end = max(w_start, round(float(getattr(w, "end")), 3))
            words.append(
                WordTimestamp(
                    word=str(getattr(w, "word")),
                    start=w_start,
                    end=w_end,
                    probability=round(float(getattr(w, "probability", 1.0)), 3),
                )
            )
        words.sort(key=lambda w: (w.start, w.end))
        entries.append((seg_start, seg_end, str(getattr(seg, "text")).strip(), words))

    entries.sort(key=lambda item: (item[0], item[1]))

    segments: list[TranscriptSegment] = []
    max_prev_end = 0.0
    for idx, (seg_start, seg_end, text, words) in enumerate(entries, start=1):
        pause_before = round(max(0.0, seg_start - max_prev_end), 3)
        overlapping_peaks = [
            p for p in peaks if p.end >= seg_start and p.start <= seg_end
        ]
        is_loud = len(overlapping_peaks) > 0
        peak_db = max((p.max_db for p in overlapping_peaks), default=None)

        segments.append(
            TranscriptSegment(
                id=idx,
                start=seg_start,
                end=seg_end,
                text=text,
                pause_before_sec=pause_before,
                is_loud=is_loud,
                peak_db=peak_db,
                words=words,
            )
        )
        max_prev_end = max(max_prev_end, seg_end)
    return segments


def prepare_video(
    video_path: Path,
    work_dir: Path,
    model_name: str = "large-v3-turbo",
    language: Optional[str] = None,
    force: bool = False,
    log_fn: Optional[Callable[[str], None]] = None,
) -> tuple[TranscriptFull, Path, Path, bool]:
    """Transcribe and analyze video, caching results in work_dir.

    Returns (transcript_full, json_path, compact_path, from_cache).
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    json_path = work_dir / "transcript_full.json"
    compact_path = work_dir / "transcript_compact.txt"

    if not force and json_path.is_file() and compact_path.is_file():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        transcript = TranscriptFull.model_validate(data)
        return transcript, json_path, compact_path, True

    def log(msg: str) -> None:
        if log_fn:
            log_fn(msg)

    normalized_lang = None if (language is None or language.strip().lower() in ("", "auto")) else language.strip()
    silence_noise_db = -35.0
    silence_min_duration = 0.5

    log("Probing video metadata (ffprobe)...")
    meta = probe_video(video_path)

    silences: list[SilenceInterval] = []
    peaks: list[AudioPeak] = []
    if meta.has_audio:
        log("Detecting silence intervals (silencedetect)...")
        silences = detect_silences(
            video_path,
            noise_db=silence_noise_db,
            min_duration=silence_min_duration,
        )
        log("Detecting loud audio peaks...")
        peaks = detect_audio_peaks(video_path)

    log(f"Loading faster-whisper model '{model_name}' (CUDA float16 with CPU fallback)...")
    model, device_used, compute_used = _load_whisper_model(model_name)
    lang_label = normalized_lang or "auto"
    log(f"Transcribing on {device_used} ({compute_used}), language='{lang_label}', word_timestamps=True...")

    try:
        raw_segments, info = model.transcribe(  # type: ignore[attr-defined]
            str(video_path),
            language=normalized_lang,
            vad_filter=True,
            word_timestamps=True,
        )
        raw_segments_list = list(raw_segments)
    except Exception as exc:
        # Runtime CUDA failure during transcribe -> fallback to CPU int8
        if device_used == "cuda":
            log(f"CUDA error during transcription ({exc}), falling back to CPU (int8)...")
            from faster_whisper import WhisperModel

            model = WhisperModel(model_name, device="cpu", compute_type="int8")
            device_used = "cpu"
            compute_used = "int8"
            raw_segments, info = model.transcribe(
                str(video_path),
                language=normalized_lang,
                vad_filter=True,
                word_timestamps=True,
            )
            raw_segments_list = list(raw_segments)
        else:
            raise

    segments = _normalize_transcript_segments(raw_segments_list, peaks)

    detected_lang = getattr(info, "language", None) or normalized_lang or "unknown"
    transcript = TranscriptFull(
        model=model_name,
        language=detected_lang,
        device_used=device_used,
        compute_type_used=compute_used,
        silence_noise_db=silence_noise_db,
        silence_min_duration=silence_min_duration,
        video=meta,
        silences=silences,
        audio_peaks=peaks,
        segments=segments,
    )

    json_path.write_text(
        transcript.model_dump_json(indent=2),
        encoding="utf-8",
    )
    compact_text = build_compact_transcript(transcript)
    compact_path.write_text(compact_text, encoding="utf-8")

    return transcript, json_path, compact_path, False
