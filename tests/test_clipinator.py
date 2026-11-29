"""Unit and FFmpeg smoke tests for Clip-I-Nator."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from typer.testing import CliRunner

from clipinator.cli import app
from clipinator.env import find_binary
from clipinator.models import (
    AudioPeak,
    ClipSegment,
    ClipSpec,
    RenderPlan,
    SilenceInterval,
    TranscriptFull,
    TranscriptSegment,
    VideoMetadata,
    WordTimestamp,
)
from clipinator.render import (
    _build_concat_xfade_filter,
    _build_format_filter,
    clean_video,
    compute_keep_segments,
    extract_snapshots,
    render_plan,
    snap_segments_to_word_boundaries,
)
from clipinator.subtitles import collect_clip_words, generate_opusclip_ass
from clipinator.transcribe import build_compact_transcript


def _sample_transcript() -> TranscriptFull:
    return TranscriptFull(
        model="large-v3-turbo",
        language="en",
        device_used="cpu",
        compute_type_used="int8",
        video=VideoMetadata(
            path="/tmp/demo.mp4",
            duration_sec=10.0,
            width=1280,
            height=720,
            fps=30.0,
            has_audio=True,
        ),
        silences=[SilenceInterval(start=2.5, end=4.0, duration=1.5)],
        audio_peaks=[AudioPeak(start=4.1, end=5.5, max_db=-6.2)],
        segments=[
            TranscriptSegment(
                id=1,
                start=0.5,
                end=2.4,
                text="Hello world.",
                pause_before_sec=0.5,
                is_loud=False,
                words=[
                    WordTimestamp(word="Hello", start=0.5, end=1.1),
                    WordTimestamp(word=" world.", start=1.2, end=2.4),
                ],
            ),
            TranscriptSegment(
                id=2,
                start=4.1,
                end=6.0,
                text="Wait what?!",
                pause_before_sec=1.7,
                is_loud=True,
                peak_db=-6.2,
                words=[
                    WordTimestamp(word="Wait", start=4.1, end=4.8),
                    WordTimestamp(word=" what?!", start=4.9, end=6.0),
                ],
            ),
        ],
    )


class TestModelsAndTranscript(unittest.TestCase):
    def test_clip_spec_validation(self) -> None:
        clip = ClipSpec(id="c1", start_sec=1.0, end_sec=5.0, format="9:16-blur", subs=True)
        self.assertEqual(len(clip.resolved_segments()), 1)

        with self.assertRaises(ValueError):
            ClipSpec(id="bad", start_sec=5.0, end_sec=2.0)

        with self.assertRaises(ValueError):
            ClipSpec(id="empty", segments=[])

    def test_compact_transcript_english_labels(self) -> None:
        compact = build_compact_transcript(_sample_transcript())
        self.assertIn("DURATION:", compact)
        self.assertIn("SEGMENTS: 2 | SILENCES: 1 | LOUD PEAKS: 1", compact)
        self.assertIn("(PAUSE_BEFORE: 1.7s) (LOUD!) Wait what?!", compact)

    def test_word_boundary_snapping(self) -> None:
        transcript = _sample_transcript()
        snapped = snap_segments_to_word_boundaries(
            [ClipSegment(start_sec=0.8, end_sec=2.0)],
            transcript=transcript,
            video_duration=10.0,
        )
        self.assertLessEqual(snapped[0].start_sec, 0.5)
        self.assertGreaterEqual(snapped[0].end_sec, 2.4)

    def test_keep_segments_and_subtitles(self) -> None:
        keeps = compute_keep_segments(
            duration_sec=10.0,
            silences=[SilenceInterval(start=2.5, end=4.0, duration=1.5)],
            min_silence=0.6,
            pad=0.12,
        )
        self.assertEqual(len(keeps), 2)
        self.assertAlmostEqual(keeps[0].end_sec, 2.62, places=2)
        self.assertAlmostEqual(keeps[1].start_sec, 3.88, places=2)

        transcript = _sample_transcript()
        words = collect_clip_words(transcript, [ClipSegment(start_sec=0.4, end_sec=6.2)])
        self.assertEqual([w.word.strip() for w in words], ["Hello", "world.", "Wait", "what?!"])

        with tempfile.TemporaryDirectory() as tmp:
            ass_path = generate_opusclip_ass(words, Path(tmp) / "test.ass")
            text = ass_path.read_text(encoding="utf-8")
            self.assertIn("Title: Clip-I-Nator Subtitles", text)
            self.assertIn("Dialogue: 0,", text)

    def test_filter_builders(self) -> None:
        self.assertEqual(len(_build_format_filter("0:v", "out", "16:9")), 1)
        self.assertEqual(len(_build_format_filter("0:v", "out", "9:16-blur")), 4)
        self.assertEqual(len(_build_format_filter("0:v", "out", "9:16-crop", 0.25)), 1)

        filters, v_out, a_out = _build_concat_xfade_filter(
            [ClipSegment(start_sec=0.0, end_sec=2.0), ClipSegment(start_sec=3.0, end_sec=5.0)],
            crossfade_sec=0.15,
            has_audio=True,
        )
        self.assertEqual(v_out, "vx1")
        self.assertEqual(a_out, "ax1")
        self.assertTrue(any("xfade=" in f for f in filters))


class TestCLIAndFFmpegSmoke(unittest.TestCase):
    def test_cli_help(self) -> None:
        runner = CliRunner()
        res = runner.invoke(app, ["--help"])
        self.assertEqual(res.exit_code, 0)
        self.assertIn("prepare", res.stdout)
        self.assertIn("snapshot", res.stdout)
        self.assertIn("render", res.stdout)
        self.assertIn("clean", res.stdout)

    def test_ffmpeg_snapshot_render_clean_smoke(self) -> None:
        try:
            ffmpeg = find_binary("ffmpeg")
        except FileNotFoundError:
            self.skipTest("ffmpeg not installed")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            video = tmp_dir / "synthetic.mp4"

            # Create a 4-second synthetic clip with speech-like tone, 1.5s silence, tone
            cmd = [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=4:size=640x360:rate=30",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1.2",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=mono:d=1.5",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=660:duration=1.3",
                "-filter_complex",
                "[1:a][2:a][3:a]concat=n=3:v=0:a=1[aout]",
                "-map",
                "0:v",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(video),
            ]
            subprocess.run(cmd, check=True)

            snaps = extract_snapshots(video, [0.5, 2.0], tmp_dir / "snaps")
            self.assertEqual(len(snaps), 2)
            self.assertTrue(all(p.is_file() and p.stat().st_size > 0 for p in snaps))

            transcript = _sample_transcript()
            transcript.video.path = str(video)
            transcript.video.duration_sec = 4.0

            plan = RenderPlan(
                clips=[
                    ClipSpec(
                        id="smoke_clip",
                        start_sec=0.0,
                        end_sec=3.5,
                        format="9:16-blur",
                        subs=True,
                    )
                ]
            )
            rendered = render_plan(video, plan, tmp_dir / "clips", transcript=transcript)
            self.assertEqual(len(rendered), 1)
            self.assertTrue(rendered[0].is_file())
            self.assertTrue((tmp_dir / "clips" / "smoke_clip.ass").is_file())

            cleaned, keeps, orig_dur = clean_video(video, tmp_dir / "cleaned.mp4", min_silence=0.6)
            self.assertTrue(cleaned.is_file())
            self.assertGreaterEqual(len(keeps), 1)
            self.assertGreater(orig_dur, 3.0)


if __name__ == "__main__":
    unittest.main()
