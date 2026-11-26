import importlib.util
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "examples" / "make_visuals.py"
spec = importlib.util.spec_from_file_location("make_visuals", MODULE_PATH)
make_visuals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_visuals)


def test_make_visuals_is_portable():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert "/work/" not in source
    assert "/usr/share/fonts" not in source
    assert make_visuals.F(12) is not None
    assert make_visuals.hms(3661) == "01:01:01"
