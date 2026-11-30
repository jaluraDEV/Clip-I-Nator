"""Clip-I-Nator CLI — Deterministic local video tool built for AI coding agents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from clipinator.env import init_environment
from clipinator.models import RenderPlan, TranscriptFull
from clipinator.render import clean_video, extract_snapshots, render_plan
from clipinator.transcribe import prepare_video

app = typer.Typer(
    name="clip-i-nator",
    help="Deterministic local video CLI designed to be operated by quota-based AI coding agents (zero cloud/LLM APIs).",
    no_args_is_help=True,
)
console = Console()


def _default_work_dir(video: Path) -> Path:
    return video.parent / f"{video.stem}_work"


@app.callback()
def main() -> None:
    """Initialize CUDA DLL paths and locate FFmpeg/FFprobe on startup."""
    init_environment()


@app.command()
def prepare(
    video: Path = typer.Argument(..., exists=True, dir_okay=False, help="Path to the input video file"),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Working directory (default: <videoname>_work/)"),
    model: str = typer.Option("large-v3-turbo", "--model", "-m", help="faster-whisper model name"),
    language: Optional[str] = typer.Option(
        None,
        "--language",
        "-l",
        help="ISO language code (e.g. en, de, ja). Omit or pass 'auto' to auto-detect.",
    ),
    force: bool = typer.Option(False, "--force", "-f", help="Ignore cached transcript and re-analyze"),
) -> None:
    """Transcribe video (word-level timestamps) and detect silences + loud audio peaks."""
    work_dir = out or _default_work_dir(video)
    console.print(f"[bold cyan]clip-i-nator prepare[/bold cyan] -> {video.name}")

    transcript, json_path, compact_path, from_cache = prepare_video(
        video_path=video,
        work_dir=work_dir,
        model_name=model,
        language=language,
        force=force,
        log_fn=lambda msg: console.print(f"  [dim]{msg}[/dim]"),
    )

    source_note = "[yellow](loaded from cache)[/yellow]" if from_cache else "[green](newly created)[/green]"
    console.print(f"Done {source_note}:")
    console.print(f"  Device:   {transcript.device_used} ({transcript.compute_type_used})")
    console.print(f"  Language: {transcript.language}")
    console.print(
        f"  Segments: {len(transcript.segments)} | Silences: {len(transcript.silences)} | "
        f"Peaks: {len(transcript.audio_peaks)}"
    )
    console.print(f"  JSON:     {json_path}")
    console.print(f"  Compact:  {compact_path}")


@app.command()
def snapshot(
    video: Path = typer.Argument(..., exists=True, dir_okay=False, help="Path to the video file"),
    times: str = typer.Option(
        ...,
        "--times",
        "-t",
        help='Comma-separated timestamps in seconds, e.g. "12.5,45.0,120.0"',
    ),
    out: Optional[Path] = typer.Option(
        None,
        "--out",
        "-o",
        help="Output folder (default: <videoname>_work/snapshots)",
    ),
) -> None:
    """Extract single-frame .jpg snapshots at specified timestamps for visual inspection."""
    out_dir = out or (_default_work_dir(video) / "snapshots")
    try:
        parsed_times = [float(x.strip()) for x in times.split(",") if x.strip()]
    except ValueError as exc:
        raise typer.BadParameter(f"Invalid timestamp format in --times: {times}") from exc

    if not parsed_times:
        raise typer.BadParameter("At least one timestamp in --times is required.")

    console.print(f"[bold cyan]clip-i-nator snapshot[/bold cyan] -> {len(parsed_times)} frame(s)")
    files = extract_snapshots(video_path=video, times=parsed_times, out_dir=out_dir)
    for f in files:
        console.print(f"  [green]OK[/green] {f}")


@app.command()
def render(
    video: Path = typer.Argument(..., exists=True, dir_okay=False, help="Path to the video file"),
    plan: Path = typer.Option(..., "--plan", "-p", exists=True, dir_okay=False, help="Path to plan.json"),
    out: Optional[Path] = typer.Option(
        None,
        "--out",
        "-o",
        help="Output folder (default: <videoname>_work/clips)",
    ),
    work_dir: Optional[Path] = typer.Option(
        None,
        "--work-dir",
        "-w",
        help="Working directory containing transcript_full.json",
    ),
) -> None:
    """Cut, reframe, subtitle, and render clips from a validated plan.json."""
    plan_data = json.loads(plan.read_text(encoding="utf-8"))
    validated_plan = RenderPlan.model_validate(plan_data)

    resolved_work = work_dir or _default_work_dir(video)
    out_dir = out or (resolved_work / "clips")
    transcript_path = resolved_work / "transcript_full.json"

    transcript: Optional[TranscriptFull] = None
    if transcript_path.is_file():
        transcript = TranscriptFull.model_validate(
            json.loads(transcript_path.read_text(encoding="utf-8"))
        )

    console.print(f"[bold cyan]clip-i-nator render[/bold cyan] -> {len(validated_plan.clips)} clip(s)")
    outputs = render_plan(
        video_path=video,
        plan=validated_plan,
        out_dir=out_dir,
        transcript=transcript,
        log_fn=lambda msg: console.print(f"  [dim]{msg}[/dim]"),
    )

    table = Table(title="Rendered Clips")
    table.add_column("File", style="green")
    for out_file in outputs:
        table.add_row(str(out_file))
    console.print(table)


@app.command()
def clean(
    video: Path = typer.Argument(..., exists=True, dir_okay=False, help="Path to the video file"),
    out: Optional[Path] = typer.Option(
        None,
        "--out",
        "-o",
        help="Output file (default: <videoname>_clean.mp4)",
    ),
    work_dir: Optional[Path] = typer.Option(
        None,
        "--work-dir",
        "-w",
        help="Working directory containing cached transcript_full.json",
    ),
    silence_thresh: float = typer.Option(-35.0, "--silence-thresh", help="Silence threshold in dB"),
    min_silence: float = typer.Option(0.6, "--min-silence", help="Minimum silence duration in seconds"),
    pad: float = typer.Option(0.12, "--pad", help="Padding around speech in seconds"),
    crossfade: float = typer.Option(0.05, "--crossfade", help="Crossfade duration between cuts in seconds"),
) -> None:
    """Remove long speech pauses via jump-cuts with smooth crossfades."""
    out_file = out or video.parent / f"{video.stem}_clean.mp4"
    resolved_work = work_dir or _default_work_dir(video)
    transcript_path = resolved_work / "transcript_full.json"

    cached_silences = None
    if transcript_path.is_file():
        t = TranscriptFull.model_validate(json.loads(transcript_path.read_text(encoding="utf-8")))
        same_thresh = abs(silence_thresh - t.silence_noise_db) < 1e-6
        covers_min_dur = min_silence >= (t.silence_min_duration - 1e-6)
        if same_thresh and covers_min_dur:
            cached_silences = t.silences
        else:
            console.print(
                f"  [dim]Re-scanning silences (cached: {t.silence_noise_db}dB / min {t.silence_min_duration}s; "
                f"requested: {silence_thresh}dB / min {min_silence}s)...[/dim]"
            )

    console.print(f"[bold cyan]clip-i-nator clean[/bold cyan] -> {video.name}")
    result_path, keeps, orig_dur = clean_video(
        video_path=video,
        out_path=out_file,
        silences=cached_silences,
        silence_thresh=silence_thresh,
        min_silence=min_silence,
        pad=pad,
        crossfade=crossfade,
        log_fn=lambda msg: console.print(f"  [dim]{msg}[/dim]"),
    )
    kept_dur = sum(k.end_sec - k.start_sec for k in keeps)
    console.print(
        f"[green]Done:[/green] {result_path} "
        f"({kept_dur:.1f}s kept from {orig_dur:.1f}s, {len(keeps)} segment(s))"
    )


if __name__ == "__main__":
    app()
