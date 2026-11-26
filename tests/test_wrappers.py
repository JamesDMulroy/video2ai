from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_wrappers_use_python_launcher_fallback():
    for name in ("video2ai.cmd", "video2ai-dragdrop.cmd"):
        data = (ROOT / name).read_bytes()
        assert b"NoDefaultCurrentDirectoryInExePath=1" in data
        assert b"where py" in data
        assert b'%PY% "%~dp0video2ai.py"' in data
        text = data.decode("utf-8")
        assert not any(line.startswith("python ") for line in text.splitlines())
        assert b"\n" not in data.replace(b"\r\n", b"")


def test_default_out_root_is_the_checkout():
    import video2ai
    assert video2ai.default_out_root() == Path(video2ai.__file__).resolve().parent
