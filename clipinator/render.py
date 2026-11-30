"""FFmpeg rendering: snapshots, 16:9 / 9:16-blur / 9:16-crop, crossfades, burn-in, and silence cleaning."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable, Optional

from clipinator.env import get_ffmpeg
from clipinator.models import ClipSegment, ClipSpec, RenderPlan, SilenceInterval, TranscriptFull
from clipinator.subtitles import collect_clip_words, generate_opusclip_ass
from clipinator.transcribe import detect_silences, probe_video


def extract_snapshots(
    video_path: Path,
    times: list[float],
    out_dir: Path,
) -> list[Path]:
    """Extract single-frame .jpg snapshots at the given timestamps (seconds)."""
    ffmpeg = get_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []

    for idx, t in enumerate(times, start=1):
        safe_t = f"{t:.2f}".replace(".", "_")
        out_file = out_dir / f"snapshot_{idx:03d}_{safe_t}s.jpg"
        cmd = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{t:.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(out_file),
        ]
        subprocess.run(cmd, check=True, encoding="utf-8", errors="replace")
        outputs.append(out_file)

    return outputs


def _build_format_filter(
    in_label: str,
    out_label: str,
    fmt: str,
    crop_x: float = 0.5,
) -> list[str]:
    """Return FFmpeg filtergraph steps converting [in_label] to [out_label] in target format."""
    if fmt == "16:9":
        return [
            f"[{in_label}]scale=1920:1080:force_original_aspect_ratio=decrease,"
            f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1[{out_label}]"
        ]
    if fmt == "9:16-blur":
        return [
            f"[{in_label}]split=2[_fg_src][_bg_src]",
            "[_bg_src]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=25:5,setsar=1[_bg]",
            "[_fg_src]scale=1080:-2,setsar=1[_fg]",
            f"[_bg][_fg]overlay=(W-w)/2:(H-h)/2[{out_label}]",
        ]
    if fmt == "9:16-crop":
        return [
            f"[{in_label}]crop=ih*9/16:ih:(iw-ih*9/16)*{crop_x:.4f}:0,"
            f"scale=1080:1920,setsar=1[{out_label}]"
        ]
    raise ValueError(f"Unknown format: {fmt}")


def _build_segment_input_args(video_path: Path, segments: list[ClipSegment]) -> list[str]:
    """Build per-segment fast input-seeking FFmpeg arguments (-ss ... -t ... -i ...)."""
    resolved = str(video_path.resolve())
    args: list[str] = []
    for seg in segments:
        dur = max(0.05, seg.end_sec - seg.start_sec)
        args.extend(["-ss", f"{seg.start_sec:.3f}", "-t", f"{dur:.3f}", "-i", resolved])
    return args


def _build_concat_xfade_filter(
    segments: list[ClipSegment],
    crossfade_sec: float,
    has_audio: bool,
    per_segment_inputs: bool = True,
) -> tuple[list[str], str, Optional[str]]:
    """Build PTS-reset + xfade/acrossfade filtergraph for 1 or more segments."""
    filters: list[str] = []
    for i, seg in enumerate(segments):
        if per_segment_inputs:
            filters.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")
            if has_audio:
                filters.append(f"[{i}:a]asetpts=PTS-STARTPTS[a{i}]")
        else:
            filters.append(
                f"[0:v]trim=start={seg.start_sec:.3f}:end={seg.end_sec:.3f},"
                f"setpts=PTS-STARTPTS[v{i}]"
            )
            if has_audio:
                filters.append(
                    f"[0:a]atrim=start={seg.start_sec:.3f}:end={seg.end_sec:.3f},"
                    f"asetpts=PTS-STARTPTS[a{i}]"
                )

    if len(segments) == 1:
        return filters, "v0", ("a0" if has_audio else None)

    v_prev = "v0"
    a_prev = "a0"
    accum_dur = segments[0].end_sec - segments[0].start_sec

    for i in range(1, len(segments)):
        seg_dur = segments[i].end_sec - segments[i].start_sec
        cf = min(crossfade_sec, accum_dur * 0.4, seg_dur * 0.4)
        v_out = f"vx{i}"
        a_out = f"ax{i}"

        if cf > 0.01:
            offset = max(0.0, accum_dur - cf)
            filters.append(
                f"[{v_prev}][v{i}]xfade=transition=fade:duration={cf:.3f}:offset={offset:.3f}[{v_out}]"
            )
            if has_audio:
                filters.append(
                    f"[{a_prev}][a{i}]acrossfade=d={cf:.3f}:c1=tri:c2=tri[{a_out}]"
                )
            accum_dur = accum_dur + seg_dur - cf
        else:
            filters.append(f"[{v_prev}][v{i}]concat=n=2:v=1:a=0[{v_out}]")
            if has_audio:
                filters.append(f"[{a_prev}][a{i}]concat=n=2:v=0:a=1[{a_out}]")
            accum_dur = accum_dur + seg_dur

        v_prev = v_out
        a_prev = a_out

    return filters, v_prev, (a_prev if has_audio else None)


def snap_segments_to_word_boundaries(
    segments: list[ClipSegment],
    transcript: Optional[TranscriptFull],
    video_duration: Optional[float] = None,
    lead_in: float = 0.08,
    tail_out: float = 0.10,
) -> list[ClipSegment]:
    """Ensure no segment starts or ends mid-word by snapping to word boundaries."""
    if transcript is None:
        return segments

    all_words = sorted(
        (w for seg in transcript.segments for w in seg.words),
        key=lambda w: (w.start, w.end),
    )
    if not all_words:
        return segments

    snapped: list[ClipSegment] = []
    for seg in segments:
        s = seg.start_sec
        e = seg.end_sec

        for w in all_words:
            if w.start < s < w.end:
                s = max(0.0, w.start - lead_in)
                break
            if s <= w.start <= e and (w.start - s) < 0.04:
                s = max(0.0, w.start - 0.05)
                break

        for w in all_words:
            if w.start < e < w.end:
                e = w.end + tail_out
                break
            if s <= w.end <= e and (e - w.end) < 0.04:
                e = w.end + 0.06
                break

        if video_duration is not None and video_duration > 0:
            e = min(video_duration, e)
        if e <= s:
            e = seg.end_sec

        snapped.append(ClipSegment(start_sec=round(s, 3), end_sec=round(e, 3)))

    return snapped


def render_clip(
    video_path: Path,
    clip: ClipSpec,
    out_dir: Path,
    transcript: Optional[TranscriptFull] = None,
    has_audio: bool = True,
) -> Path:
    """Render a single ClipSpec to <out_dir>/<clip.id>.mp4."""
    ffmpeg = get_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{clip.id}.mp4"
    video_dur = transcript.video.duration_sec if transcript is not None else None
    segments = snap_segments_to_word_boundaries(
        clip.resolved_segments(),
        transcript=transcript,
        video_duration=video_dur,
    )

    ass_filename: Optional[str] = None
    if clip.subs:
        if transcript is None:
            raise ValueError(
                f"Clip '{clip.id}' has subs=true, but no transcript_full.json was found. "
                "Please run 'clip-i-nator prepare' first."
            )
        words = collect_clip_words(transcript, segments, crossfade_sec=clip.crossfade_sec)
        ass_path = out_dir / f"{clip.id}.ass"
        generate_opusclip_ass(
            words=words,
            out_path=ass_path,
            video_format=clip.format,
            highlight_color=clip.highlight_color,
        )
        ass_filename = ass_path.name

    input_args = _build_segment_input_args(video_path, segments)
    if len(segments) == 1:
        filters: list[str] = []
        v_label = "0:v"
        a_label: Optional[str] = "0:a" if has_audio else None
    else:
        filters, v_label, a_label = _build_concat_xfade_filter(
            segments=segments,
            crossfade_sec=clip.crossfade_sec,
            has_audio=has_audio,
            per_segment_inputs=True,
        )

    filters.extend(_build_format_filter(v_label, "vfmt", clip.format, clip.crop_x))

    final_v = "vfmt"
    if ass_filename is not None:
        # Running ffmpeg with cwd=out_dir and relative ass filename avoids Windows C:\ colon escaping issues
        filters.append(f"[vfmt]ass={ass_filename}[vsub]")
        final_v = "vsub"

    filter_complex = ";".join(filters)

    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        *input_args,
        "-filter_complex",
        filter_complex,
        "-map",
        f"[{final_v}]",
    ]
    if a_label is not None:
        a_map = a_label if ":" in a_label else f"[{a_label}]"
        cmd.extend(["-map", a_map])
    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
        ]
    )
    if a_label is not None:
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])
    cmd.append(str(out_file.name))

    subprocess.run(
        cmd,
        cwd=str(out_dir.resolve()),
        check=True,
        encoding="utf-8",
        errors="replace",
    )
    return out_file


def render_plan(
    video_path: Path,
    plan: RenderPlan,
    out_dir: Path,
    transcript: Optional[TranscriptFull] = None,
    log_fn: Optional[Callable[[str], None]] = None,
) -> list[Path]:
    """Render all clips in a validated RenderPlan."""
    meta = probe_video(video_path)
    rendered: list[Path] = []
    for clip in plan.clips:
        if log_fn:
            log_fn(f"Rendering {clip.id} ({clip.format}, subs={clip.subs})...")
        out_file = render_clip(
            video_path=video_path,
            clip=clip,
            out_dir=out_dir,
            transcript=transcript,
            has_audio=meta.has_audio,
        )
        rendered.append(out_file)
    return rendered


def compute_keep_segments(
    duration_sec: float,
    silences: list[SilenceInterval],
    min_silence: float = 0.6,
    pad: float = 0.12,
) -> list[ClipSegment]:
    """Invert silence intervals >= min_silence into speech keep-segments with padding."""
    long_silences = [s for s in silences if s.duration >= min_silence]
    if not long_silences:
        return [ClipSegment(start_sec=0.0, end_sec=round(duration_sec, 3))]

    raw_keeps: list[ClipSegment] = []
    cursor = 0.0
    for s in sorted(long_silences, key=lambda x: x.start):
        seg_start = max(0.0, cursor - pad)
        seg_end = min(duration_sec, s.start + pad)
        if seg_end - seg_start > 0.08:
            raw_keeps.append(ClipSegment(start_sec=round(seg_start, 3), end_sec=round(seg_end, 3)))
        cursor = s.end

    if cursor < duration_sec:
        seg_start = max(0.0, cursor - pad)
        seg_end = duration_sec
        if seg_end - seg_start > 0.08:
            raw_keeps.append(ClipSegment(start_sec=round(seg_start, 3), end_sec=round(seg_end, 3)))

    merged: list[ClipSegment] = []
    for seg in raw_keeps:
        if merged and seg.start_sec <= merged[-1].end_sec:
            merged[-1] = ClipSegment(
                start_sec=merged[-1].start_sec,
                end_sec=max(merged[-1].end_sec, seg.end_sec),
            )
        else:
            merged.append(seg)
    return merged


def clean_video(
    video_path: Path,
    out_path: Path,
    silences: Optional[list[SilenceInterval]] = None,
    silence_thresh: float = -35.0,
    min_silence: float = 0.6,
    pad: float = 0.12,
    crossfade: float = 0.05,
    log_fn: Optional[Callable[[str], None]] = None,
) -> tuple[Path, list[ClipSegment], float]:
    """Remove long silences via jump-cuts with short crossfades.

    Returns (out_path, keep_segments, original_duration_sec).
    """
    ffmpeg = get_ffmpeg()
    meta = probe_video(video_path)
    if silences is None:
        if log_fn:
            log_fn(f"Scanning for silences (noise={silence_thresh}dB, min={min_silence}s)...")
        silences = detect_silences(video_path, noise_db=silence_thresh, min_duration=min_silence)

    keeps = compute_keep_segments(
        duration_sec=meta.duration_sec,
        silences=silences,
        min_silence=min_silence,
        pad=pad,
    )
    if log_fn:
        kept_dur = sum(k.end_sec - k.start_sec for k in keeps)
        log_fn(
            f"Keeping {len(keeps)} speech segment(s) ({kept_dur:.1f}s of {meta.duration_sec:.1f}s)..."
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    chunk_size = 25
    if len(keeps) <= chunk_size:
        _render_keep_chunk(ffmpeg, video_path, keeps, crossfade, meta.has_audio, out_path)
    else:
        tmp_dir = out_path.parent / f".tmp_clean_{out_path.stem}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        chunk_files: list[Path] = []
        try:
            for idx in range(0, len(keeps), chunk_size):
                chunk = keeps[idx : idx + chunk_size]
                chunk_file = tmp_dir / f"chunk_{idx // chunk_size:03d}.mp4"
                _render_keep_chunk(ffmpeg, video_path, chunk, crossfade, meta.has_audio, chunk_file)
                chunk_files.append(chunk_file)

            concat_list = tmp_dir / "concat.txt"
            concat_list.write_text(
                "\n".join(f"file '{cf.resolve().as_posix()}'" for cf in chunk_files),
                encoding="utf-8",
            )
            subprocess.run(
                [
                    str(ffmpeg),
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat_list),
                    "-c",
                    "copy",
                    str(out_path),
                ],
                check=True,
                encoding="utf-8",
                errors="replace",
            )
        finally:
            for cf in chunk_files:
                cf.unlink(missing_ok=True)
            (tmp_dir / "concat.txt").unlink(missing_ok=True)
            if tmp_dir.exists():
                try:
                    tmp_dir.rmdir()
                except OSError:
                    pass

    return out_path, keeps, meta.duration_sec


def _render_keep_chunk(
    ffmpeg: Path,
    video_path: Path,
    segments: list[ClipSegment],
    crossfade: float,
    has_audio: bool,
    out_path: Path,
) -> None:
    input_args = _build_segment_input_args(video_path, segments)
    filters, v_label, a_label = _build_concat_xfade_filter(
        segments=segments,
        crossfade_sec=crossfade,
        has_audio=has_audio,
        per_segment_inputs=True,
    )
    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        *input_args,
        "-filter_complex",
        ";".join(filters),
        "-map",
        f"[{v_label}]",
    ]
    if a_label is not None:
        a_map = a_label if ":" in a_label else f"[{a_label}]"
        cmd.extend(["-map", a_map])
    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
        ]
    )
    if a_label is not None:
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])
    cmd.append(str(out_path.resolve()))
    subprocess.run(cmd, check=True, encoding="utf-8", errors="replace")
