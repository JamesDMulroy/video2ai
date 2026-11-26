"""Unit tests for video2ai's pure core helpers."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("video2ai", ROOT / "video2ai.py")
v2a = importlib.util.module_from_spec(spec)
sys.modules["video2ai"] = v2a  # dataclasses look the module up by name
spec.loader.exec_module(v2a)


def test_timestamps():
    assert v2a.ts(0) == "00:00:00"
    assert v2a.ts(3725.9) == "01:02:05"
    assert v2a.ts(-5) == "00:00:00"
    assert v2a.ts_file(61) == "00-01-01"
    assert v2a.srt_time(1.5) == "00:00:01,500"
    assert v2a.vtt_time(1.5) == "00:00:01.500"


def test_clean_ocr_filters_noise_and_collapses_repeats():
    result = v2a.clean_ocr("x\n!!!\nA!??\nPEOPLE USE\nPEOPLE USE\n")
    assert result == "PEOPLE USE"


def test_hamming_distance():
    assert v2a.hamming(0b1010, 0b0011) == 2


def test_write_transcript_files(tmp_path):
    segments = [
        v2a.Segment(start=0, end=1, text="Hello"),
        v2a.Segment(start=1, end=2, text="World"),
    ]
    meta = {"model": "tiny.en", "language": "en", "audio_duration_s": 2}

    v2a.write_transcript_files(segments, tmp_path, meta)

    srt = (tmp_path / "transcript.srt").read_text(encoding="utf-8")
    assert srt.startswith("1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    assert (tmp_path / "transcript.vtt").read_text(encoding="utf-8").startswith("WEBVTT")
    assert "**[00:00:00]**" in (tmp_path / "TRANSCRIPT.md").read_text(encoding="utf-8")
