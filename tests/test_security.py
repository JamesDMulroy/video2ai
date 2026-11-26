"""Security checks for video2ai: no tool from the current folder, safe output names, playlists refused,
reused index entries confined to the tool's own outputs. Run: python -m pytest tests"""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("video2ai", ROOT / "video2ai.py")
v2a = importlib.util.module_from_spec(spec)
sys.modules["video2ai"] = v2a  # dataclasses look the module up by name
spec.loader.exec_module(v2a)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def test_find_tool_never_uses_the_current_folder(tmp_path, monkeypatch):
    planted = tmp_path / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    planted.write_bytes(b"")
    planted.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", "relative" + os.sep + "bin"]))
    assert v2a.find_tool("ffmpeg") is None
    monkeypatch.setenv("PATH", str(tmp_path))
    assert v2a.find_tool("ffmpeg") == str(planted)


@pytest.mark.skipif(os.name != "nt", reason="Windows extension rule")
def test_find_tool_ignores_batch_files(tmp_path, monkeypatch):
    (tmp_path / "ffmpeg.cmd").write_text("@echo off\n")
    monkeypatch.setenv("PATH", str(tmp_path))
    assert v2a.find_tool("ffmpeg") is None


@pytest.mark.parametrize("stem, expected", [("..", "video"), (".", "video"), ("...", "video"),
                                            ("../../etc", "_.._etc"), ("My Talk", "My_Talk"),
                                            (".hidden", "hidden")])
def test_safe_name(stem, expected):
    name = v2a.safe_name(stem)
    assert name == expected
    assert name not in ("", ".", "..") and "/" not in name and "\\" not in name


@pytest.mark.parametrize("entry, ok", [
    ({"file": "frames/00-01-02.jpg", "ocr_file": "ocr/00-01-02.txt"}, True),
    ({"file": "frames/123-01-02.jpg", "ocr_file": None}, True),
    ({"file": "../../secret.jpg", "ocr_file": None}, False),
    ({"file": "frames/00-01-02.jpg", "ocr_file": "../../.ssh/id_rsa"}, False),
    ({"file": "C:/x/frames/00-01-02.jpg", "ocr_file": None}, False),
])
def test_reused_index_entries_stay_in_the_output(entry, ok):
    assert v2a.reused_frame_ok(v2a.Frame(t=0, reason="interval", **entry)) is ok


def test_run_resolves_the_program_first(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(FileNotFoundError):
        v2a.run(["ffmpeg", "-version"])


needs_ffmpeg = pytest.mark.skipif(not (v2a.find_tool("ffmpeg") and v2a.find_tool("ffprobe")),
                                  reason="ffmpeg/ffprobe not on PATH")


@needs_ffmpeg
def test_playlist_disguised_as_video_is_refused(tmp_path):
    """An ffconcat script named .mkv would pull other local files into the frames: refused after probing."""
    subprocess.run([v2a.find_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=1:size=64x64:rate=5",
                    str(tmp_path / "seg.mp4")], check=True, creationflags=NO_WINDOW, timeout=120)
    fake = tmp_path / "talk.mkv"
    fake.write_text("ffconcat version 1.0\nfile 'seg.mp4'\n")
    with pytest.raises(SystemExit, match="refusing"):
        v2a.probe(fake)


@needs_ffmpeg
def test_end_to_end_on_a_generated_video(tmp_path):
    video = tmp_path / "clip.mp4"
    subprocess.run([v2a.find_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=10",
                    str(video)], check=True, creationflags=NO_WINDOW, timeout=120)
    out = tmp_path / "out"
    done = subprocess.run([sys.executable, "-I", str(ROOT / "video2ai.py"), str(video), "--out", str(out),
                           "--no-ocr", "--interval", "1", "--min-gap", "0.5"],
                          capture_output=True, text=True, creationflags=NO_WINDOW, timeout=300)
    assert done.returncode == 0, done.stderr
    assert (out / "TIMELINE.md").exists() and list((out / "frames").glob("*.jpg"))
    timeline = (out / "TIMELINE.md").read_text(encoding="utf-8")
    index_text = (out / "index.json").read_text(encoding="utf-8")
    assert str(tmp_path) not in timeline
    assert str(tmp_path) not in index_text
    assert "Read tool" not in timeline
    assert json.loads(index_text)["source"]["path"] == video.name
    assert "out" not in json.loads(index_text)["settings"]

    record_out = tmp_path / "record-path-out"
    recorded = subprocess.run([sys.executable, "-I", str(ROOT / "video2ai.py"), str(video), "--out", str(record_out),
                               "--no-ocr", "--interval", "1", "--min-gap", "0.5", "--record-path"],
                              capture_output=True, text=True, creationflags=NO_WINDOW, timeout=300)
    assert recorded.returncode == 0, recorded.stderr
    assert json.loads((record_out / "index.json").read_text(encoding="utf-8"))["source"]["path"] == str(video)
