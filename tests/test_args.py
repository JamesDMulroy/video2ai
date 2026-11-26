import argparse

import pytest

import video2ai


@pytest.fixture
def defaults():
    return argparse.Namespace(
        threads=4,
        scene=0.04,
        interval=15.0,
        min_gap=2.5,
        max_frames=400,
        width=1568,
        quality=3,
        dedupe=10,
        ocr_cap=1400,
        ocr_lang="eng",
    )


def test_validate_args_defaults(defaults):
    assert video2ai.validate_args(defaults) is None


def test_validate_args_ocr_language(defaults):
    defaults.ocr_lang = "eng+fra"
    assert video2ai.validate_args(defaults) is None
    for value in ("eng;rm", "-l"):
        defaults.ocr_lang = value
        assert video2ai.validate_args(defaults)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("interval", 0),
        ("interval", -1),
        ("interval", float("nan")),
        ("max_frames", 0),
        ("scene", 2),
        ("width", 0),
        ("quality", 99),
        ("threads", 0),
    ],
)
def test_validate_args_bad_values(defaults, field, value):
    setattr(defaults, field, value)
    assert video2ai.validate_args(defaults)


def test_build_frame_times_rejects_zero_interval():
    with pytest.raises(ValueError):
        video2ai.build_frame_times(10, [], 0, 1, 5)


def test_wav_removed_when_transcription_fails(tmp_path, monkeypatch):
    wav = tmp_path / "audio16k.wav"

    def fake_extract_audio(video, path):
        path.write_bytes(b"dummy")

    def fail_transcribe(*args):
        raise RuntimeError("transcription failed")

    monkeypatch.setattr(video2ai, "extract_audio", fake_extract_audio)
    monkeypatch.setattr(video2ai, "transcribe", fail_transcribe)
    args = argparse.Namespace(
        device="cpu", model="small.en", lang=None, threads=4, keep_wav=False,
    )

    with pytest.raises(RuntimeError):
        video2ai.transcribe_to_files(tmp_path / "video.mp4", tmp_path, args,
                                     {"name": "video.mp4"})

    assert not wav.exists()
