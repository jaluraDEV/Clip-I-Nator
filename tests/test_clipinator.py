"""Unit and FFmpeg smoke tests for Clip-I-Nator."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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
    _build_segment_input_args,
    clean_video,
    compute_keep_segments,
    extract_snapshots,
    render_plan,
    snap_segments_to_word_boundaries,
)
from clipinator.subtitles import collect_clip_words, generate_opusclip_ass
from clipinator.transcribe import (
    _find_peaks_from_rms_windows,
    _normalize_transcript_segments,
    build_compact_transcript,
    detect_audio_peaks,
)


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
        self.assertTrue(any(f.startswith("[0:v]setpts=PTS-STARTPTS[v0]") for f in filters))
        self.assertTrue(any(f.startswith("[1:v]setpts=PTS-STARTPTS[v1]") for f in filters))

        input_args = _build_segment_input_args(
            Path("demo.mp4"),
            [ClipSegment(start_sec=10.0, end_sec=12.5), ClipSegment(start_sec=40.0, end_sec=43.0)],
        )
        self.assertEqual(input_args.count("-ss"), 2)
        self.assertEqual(input_args.count("-i"), 2)
        self.assertIn("10.000", input_args)
        self.assertIn("40.000", input_args)

    def test_find_peaks_from_rms_windows(self) -> None:
        # Flat audio should not produce false loud peaks
        flat = [(float(i), -21.0) for i in range(6)]
        self.assertEqual(_find_peaks_from_rms_windows(flat), [])

        # Silence-only windows should return no peaks
        silent = [(0.0, -70.0), (1.0, -68.0)]
        self.assertEqual(_find_peaks_from_rms_windows(silent), [])

        # Loud burst above normal speech baseline should be detected and merged
        windows = [
            (0.0, -72.0),  # silent intro ignored in baseline
            (1.0, -32.0),
            (2.0, -31.0),
            (3.0, -30.5),
            (4.0, -18.0),
            (5.0, -19.5),
            (6.0, -31.5),
        ]
        peaks = _find_peaks_from_rms_windows(windows, window_sec=1.0, top_percentile_offset_db=6.0)
        self.assertEqual(len(peaks), 1)
        self.assertAlmostEqual(peaks[0].start, 4.0)
        self.assertAlmostEqual(peaks[0].end, 6.0)
        self.assertAlmostEqual(peaks[0].max_db, -18.0)

    def test_normalize_transcript_segments_sorts_and_recomputes_pauses(self) -> None:
        raw = [
            SimpleNamespace(
                start=12.0,
                end=14.0,
                text=" Second chronologically ",
                words=[
                    SimpleNamespace(word=" chronologically", start=12.6, end=14.0, probability=0.9),
                    SimpleNamespace(word="Second", start=12.0, end=12.5, probability=0.95),
                ],
            ),
            SimpleNamespace(
                start=5.0,
                end=7.5,
                text=" First chronologically ",
                words=[],
            ),
        ]
        peaks = [AudioPeak(start=11.5, end=13.0, max_db=-18.0)]
        normalized = _normalize_transcript_segments(raw, peaks)

        self.assertEqual([s.id for s in normalized], [1, 2])
        self.assertEqual(normalized[0].text, "First chronologically")
        self.assertAlmostEqual(normalized[0].pause_before_sec, 5.0)
        self.assertFalse(normalized[0].is_loud)

        self.assertEqual(normalized[1].text, "Second chronologically")
        self.assertAlmostEqual(normalized[1].pause_before_sec, 4.5)
        self.assertTrue(normalized[1].is_loud)
        self.assertEqual([w.word.strip() for w in normalized[1].words], ["Second", "chronologically"])


class TestCLIAndFFmpegSmoke(unittest.TestCase):
    def test_cli_help(self) -> None:
        runner = CliRunner()
        res = runner.invoke(app, ["--help"])
        self.assertEqual(res.exit_code, 0)
        self.assertIn("prepare", res.stdout)
        self.assertIn("snapshot", res.stdout)
        self.assertIn("render", res.stdout)
        self.assertIn("clean", res.stdout)

    def test_cli_clean_respects_cache_compatibility(self) -> None:
        runner = CliRunner()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            video = tmp_dir / "demo.mp4"
            video.write_bytes(b"fake")
            work_dir = tmp_dir / "demo_work"
            work_dir.mkdir()

            t = _sample_transcript()
            t.silence_noise_db = -35.0
            t.silence_min_duration = 0.5
            (work_dir / "transcript_full.json").write_text(
                t.model_dump_json(),
                encoding="utf-8",
            )

            with patch("clipinator.cli.clean_video") as mock_clean:
                mock_clean.return_value = (tmp_dir / "demo_clean.mp4", [ClipSegment(start_sec=0.0, end_sec=2.0)], 4.0)

                # Matching threshold and >= cached min_duration -> reuses cached silences
                res1 = runner.invoke(app, ["clean", str(video)])
                self.assertEqual(res1.exit_code, 0)
                self.assertEqual(mock_clean.call_args.kwargs["silences"], t.silences)

                # Different --silence-thresh -> invalidates cached silences
                res2 = runner.invoke(app, ["clean", str(video), "--silence-thresh", "-28.0"])
                self.assertEqual(res2.exit_code, 0)
                self.assertIsNone(mock_clean.call_args.kwargs["silences"])

                # Smaller --min-silence than cached -> invalidates cached silences
                res3 = runner.invoke(app, ["clean", str(video), "--min-silence", "0.3"])
                self.assertEqual(res3.exit_code, 0)
                self.assertIsNone(mock_clean.call_args.kwargs["silences"])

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
                    ),
                    ClipSpec(
                        id="smoke_montage",
                        segments=[
                            ClipSegment(start_sec=0.0, end_sec=1.2),
                            ClipSegment(start_sec=2.5, end_sec=3.8),
                        ],
                        format="9:16-crop",
                        crop_x=0.5,
                        subs=True,
                        crossfade_sec=0.15,
                    ),
                ]
            )
            rendered = render_plan(video, plan, tmp_dir / "clips", transcript=transcript)
            self.assertEqual(len(rendered), 2)
            self.assertTrue(all(p.is_file() and p.stat().st_size > 0 for p in rendered))
            self.assertTrue((tmp_dir / "clips" / "smoke_clip.ass").is_file())
            self.assertTrue((tmp_dir / "clips" / "smoke_montage.ass").is_file())

            cleaned, keeps, orig_dur = clean_video(video, tmp_dir / "cleaned.mp4", min_silence=0.6)
            self.assertTrue(cleaned.is_file())
            self.assertGreaterEqual(len(keeps), 1)
            self.assertGreater(orig_dur, 3.0)

    def test_ffmpeg_detect_audio_peaks_smoke(self) -> None:
        try:
            ffmpeg = find_binary("ffmpeg")
        except FileNotFoundError:
            self.skipTest("ffmpeg not installed")

        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "peaks.mp4"
            cmd = [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=5:size=320x240:rate=30",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=2.0,volume=0.04",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=520:duration=1.2,volume=0.6",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1.8,volume=0.04",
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
            peaks = detect_audio_peaks(video)
            self.assertGreaterEqual(len(peaks), 1)
            self.assertTrue(any(p.start <= 3.1 and p.end >= 2.0 for p in peaks))


if __name__ == "__main__":
    unittest.main()
