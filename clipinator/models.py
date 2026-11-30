"""Pydantic data models for transcripts, audio analysis, and render plans."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, model_validator


class WordTimestamp(BaseModel):
    word: str
    start: float
    end: float
    probability: float = 1.0


class TranscriptSegment(BaseModel):
    id: int
    start: float
    end: float
    text: str
    pause_before_sec: float = 0.0
    is_loud: bool = False
    peak_db: Optional[float] = None
    words: list[WordTimestamp] = Field(default_factory=list)


class SilenceInterval(BaseModel):
    start: float
    end: float
    duration: float


class AudioPeak(BaseModel):
    start: float
    end: float
    max_db: float


class VideoMetadata(BaseModel):
    path: str
    duration_sec: float
    width: int
    height: int
    fps: float
    has_audio: bool = True


class TranscriptFull(BaseModel):
    version: str = "1.0"
    model: str
    language: str
    device_used: str
    compute_type_used: str
    silence_noise_db: float = -35.0
    silence_min_duration: float = 0.5
    video: VideoMetadata
    silences: list[SilenceInterval] = Field(default_factory=list)
    audio_peaks: list[AudioPeak] = Field(default_factory=list)
    segments: list[TranscriptSegment] = Field(default_factory=list)


class ClipSegment(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)

    @model_validator(mode="after")
    def check_order(self) -> "ClipSegment":
        if self.end_sec <= self.start_sec:
            raise ValueError(
                f"end_sec ({self.end_sec}) must be greater than start_sec ({self.start_sec})"
            )
        return self


class ClipSpec(BaseModel):
    id: str = Field(min_length=1)
    title: str = ""
    start_sec: Optional[float] = Field(default=None, ge=0.0)
    end_sec: Optional[float] = Field(default=None, gt=0.0)
    segments: Optional[list[ClipSegment]] = None
    format: Literal["16:9", "9:16-blur", "9:16-crop"] = "16:9"
    crop_x: float = Field(default=0.5, ge=0.0, le=1.0)
    subs: bool = False
    highlight_color: str = "&H0000FFFF"  # ASS BGR yellow (#FFFF00)
    crossfade_sec: float = Field(default=0.15, ge=0.0, le=2.0)

    @model_validator(mode="after")
    def check_time_bounds(self) -> "ClipSpec":
        if self.segments is not None:
            if len(self.segments) == 0:
                raise ValueError(f"Clip '{self.id}': segments must not be empty")
        else:
            if self.start_sec is None or self.end_sec is None:
                raise ValueError(
                    f"Clip '{self.id}': provide either start_sec & end_sec or segments"
                )
            if self.end_sec <= self.start_sec:
                raise ValueError(
                    f"Clip '{self.id}': end_sec ({self.end_sec}) must be greater than start_sec ({self.start_sec})"
                )
        return self

    def resolved_segments(self) -> list[ClipSegment]:
        if self.segments:
            return self.segments
        assert self.start_sec is not None and self.end_sec is not None
        return [ClipSegment(start_sec=self.start_sec, end_sec=self.end_sec)]


class RenderPlan(BaseModel):
    clips: list[ClipSpec] = Field(min_length=1)
