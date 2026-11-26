#!/usr/bin/env python3
"""
video2ai - decompose a video into artifacts an LLM (Claude, Codex) can actually read.

An LLM takes text and still images. It takes no video and no audio. So we produce:

  TIMELINE.md    one chronological stream: speech + frame refs + on-screen text
  TRANSCRIPT.md  prose transcript with [hh:mm:ss] anchors
  transcript.srt / .vtt / .json   subtitle + machine-readable segments (word-level times)
  frames/        stills named by timestamp, sized for vision models
  ocr/           full on-screen text per frame
  storyboard/    contact sheets with burned-in timestamps, for fast skimming
  index.json     everything, machine-readable

Usage:
  python video2ai.py "path/to/Some Video.mkv"
  python video2ai.py video.mkv --model medium.en --interval 15 --scene 0.10
  python video2ai.py video.mkv --no-ocr --skip-transcribe
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #

def find_tool(name: str) -> str | None:
    """Full path of a program on PATH. Only absolute PATH entries are searched, never the current
    folder, so an ffmpeg.exe planted next to a downloaded video cannot run in place of the real one.
    On Windows only .exe/.com files count (a .bat/.cmd re-parses its arguments through cmd.exe)."""
    exts = (".exe", ".com") if os.name == "nt" else ("",)
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip().strip('"')
        if not folder or not os.path.isabs(folder):
            continue
        for ext in exts:
            cand = os.path.join(folder, name + ext)
            if os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
    return None


TESSERACT_CANDIDATES = [
    find_tool("tesseract"),
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


def find_tesseract() -> str | None:
    for c in TESSERACT_CANDIDATES:
        if c and Path(c).exists():
            return c
    return None


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    """Run a program with an argument list (never a shell), resolved to its full path first."""
    exe = cmd[0] if os.path.isabs(cmd[0]) else find_tool(cmd[0])
    if not exe:
        raise FileNotFoundError(f"{cmd[0]} not found on PATH")
    return subprocess.run(
        [exe, *cmd[1:]],
        stdout=kw.pop("stdout", subprocess.PIPE),
        stderr=kw.pop("stderr", subprocess.PIPE),
        text=True,
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        **kw,
    )


def safe_name(stem: str) -> str:
    """A folder name made from a video's name: word characters, dots and dashes only, never "." or ".."
    (a video named "...mp4" must not write its output into the folder above out/)."""
    name = re.sub(r"[^\w.-]+", "_", stem).strip(".")
    return name or "video"


def reused_frame_ok(f: "Frame") -> bool:
    """A frame entry read back from an existing index.json may name only this tool's own outputs."""
    return (re.fullmatch(r"frames/\d{2,}-\d{2}-\d{2}\.jpg", f.file or "") is not None
            and (f.ocr_file is None or re.fullmatch(r"ocr/\d{2,}-\d{2}-\d{2}\.txt", f.ocr_file) is not None))


def ts(seconds: float, sep: str = ":") -> str:
    """0.0 -> 00:00:00"""
    s = max(0.0, seconds)
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02d}{sep}{m:02d}{sep}{sec:02d}"


def ts_file(seconds: float) -> str:
    return ts(seconds, sep="-")


def srt_time(seconds: float) -> str:
    s = max(0.0, seconds)
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    ms = int(round((s - int(s)) * 1000))
    return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"


def vtt_time(seconds: float) -> str:
    return srt_time(seconds).replace(",", ".")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --------------------------------------------------------------------------- #
# stage 1 - probe
# --------------------------------------------------------------------------- #

# Read the input as a local file only. A "video" can really be a playlist (HLS, concat, DASH) that
# makes ffmpeg fetch URLs or pull other local files into the frames; neither is a video to decompose.
INPUT_GUARD = ["-protocol_whitelist", "file"]
REFUSED_FORMATS = {"hls", "applehttp", "concat", "ffconcat", "dash", "ffmetadata", "lavfi", "tty"}


def probe(video: Path, record_path: bool = False) -> dict:
    cp = run([
        "ffprobe", "-v", "error", *INPUT_GUARD, "-print_format", "json",
        "-show_format", "-show_streams", str(video),
    ])
    if cp.returncode != 0:
        sys.exit(f"ffprobe failed: {cp.stderr.strip()}")
    data = json.loads(cp.stdout)
    formats = set(str(data.get("format", {}).get("format_name", "")).split(","))
    if formats & REFUSED_FORMATS:
        sys.exit(f"refusing {video.name}: it is a {data['format']['format_name']} playlist or script, "
                 "not a video file")
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    num, _, den = (v or {}).get("r_frame_rate", "0/1").partition("/")
    fps = float(num) / float(den) if den and float(den) else 0.0
    return {
        "path": str(video) if record_path else video.name,
        "name": video.name,
        "duration_s": float(data["format"]["duration"]),
        "size_bytes": int(data["format"]["size"]),
        "has_audio": a is not None,
        "video": {
            "codec": (v or {}).get("codec_name"),
            "width": (v or {}).get("width"),
            "height": (v or {}).get("height"),
            "fps": round(fps, 3),
        },
        "audio": {
            "codec": (a or {}).get("codec_name"),
            "sample_rate": (a or {}).get("sample_rate"),
            "channels": (a or {}).get("channels"),
        } if a else None,
    }


# --------------------------------------------------------------------------- #
# stage 2 - transcribe
# --------------------------------------------------------------------------- #

@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list[dict] = field(default_factory=list)


def extract_audio(video: Path, wav: Path) -> None:
    log(f"extracting audio -> {wav.name}")
    cp = run([
        "ffmpeg", "-y", "-v", "error", *INPUT_GUARD, "-i", str(video),
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav),
    ])
    if cp.returncode != 0:
        sys.exit(f"audio extract failed: {cp.stderr.strip()}")


MODEL_LADDER = ["large-v3", "medium.en", "small.en", "base.en", "tiny.en"]


def free_commit_gb() -> float | None:
    """Windows commit headroom. A box near its commit limit cannot hand MKL the
    large contiguous blocks it wants, and ctranslate2 dies with mkl_malloc."""
    if os.name != "nt":
        return None
    cp = run(["powershell", "-NoProfile", "-Command",
              "(Get-CimInstance Win32_OperatingSystem).FreeVirtualMemory"])
    try:
        return int(cp.stdout.strip()) / 1024 / 1024
    except (ValueError, AttributeError):
        return None


def load_model(model_name: str, device: str, compute: str, threads: int):
    """Load the requested model, stepping down the size ladder if the machine
    cannot allocate. Better a smaller model than no transcript."""
    from faster_whisper import WhisperModel

    start = MODEL_LADDER.index(model_name) if model_name in MODEL_LADDER else 0
    tries = ([model_name] if model_name not in MODEL_LADDER else []) + \
        MODEL_LADDER[start:]

    last_err = None
    for i, name in enumerate(tries):
        try:
            log(f"loading whisper model '{name}' ({device}/{compute}, {threads} threads)"
                + (" - first run downloads it" if i == 0 else " - fallback after OOM"))
            return WhisperModel(name, device=device, compute_type=compute,
                                cpu_threads=threads), name
        except (RuntimeError, MemoryError) as e:
            last_err = e
            if "malloc" not in str(e).lower() and "memory" not in str(e).lower():
                raise
            log(f"  '{name}' could not allocate ({str(e).strip()[:80]}) - stepping down")
    free = free_commit_gb()
    raise SystemExit(
        f"could not load any whisper model - machine is out of memory.\n"
        f"last error: {last_err}\n"
        f"free commit: {free:.1f} GB" if free else str(last_err))


def enable_cuda_dlls() -> None:
    """CUDA 12 cuBLAS/cuDNN 9 come from the nvidia-*-cu12 pip wheels; put their
    bin dirs where ctranslate2's lazy LoadLibrary calls will find them."""
    import importlib.util
    spec = importlib.util.find_spec("nvidia")
    if not spec or not spec.submodule_search_locations:
        return
    root = Path(list(spec.submodule_search_locations)[0])
    for b in root.glob("*/bin"):
        os.add_dll_directory(str(b))
        os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")


def cuda_compute_type() -> str:
    # Pascal (GTX 10xx) has no usable float16; int8 weights + fp32 math is fastest there
    import ctranslate2
    have = ctranslate2.get_supported_compute_types("cuda")
    for c in ("float16", "int8_float32", "int8", "float32"):
        if c in have:
            return c
    return "float32"


def cuda_available() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def transcribe(wav: Path, model_name: str, device: str, lang: str | None,
               threads: int) -> tuple[list[Segment], dict]:
    if device == "cuda":
        try:
            enable_cuda_dlls()
            return _transcribe(wav, model_name, "cuda", cuda_compute_type(), lang, threads)
        except (RuntimeError, OSError) as e:
            log(f"  cuda transcription failed ({str(e).strip()[:100]}) - falling back to cpu")
    return _transcribe(wav, model_name, "cpu", "int8", lang, threads)


def _transcribe(wav: Path, model_name: str, device: str, compute: str,
                lang: str | None, threads: int) -> tuple[list[Segment], dict]:

    free = free_commit_gb()
    if free is not None:
        log(f"free commit: {free:.1f} GB")
        if free < 3.0:
            threads = min(threads, 2)
            log(f"  low memory - capping to {threads} threads to shrink MKL workspace")
    # MKL sizes its scratch buffers per thread; cap it at the source too
    os.environ["OMP_NUM_THREADS"] = str(threads)

    model, model_name = load_model(model_name, device, compute, threads)

    log("transcribing (this is the slow part)")
    seg_iter, info = model.transcribe(
        str(wav),
        language=lang,
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        word_timestamps=True,
        condition_on_previous_text=False,   # avoids runaway repetition loops
    )

    out: list[Segment] = []
    for s in seg_iter:
        words = [{"w": w.word, "s": round(w.start, 2), "e": round(w.end, 2)}
                 for w in (s.words or [])]
        out.append(Segment(round(s.start, 2), round(s.end, 2), s.text.strip(), words))
        if len(out) % 25 == 0:
            log(f"  ... {ts(s.end)} / {ts(info.duration)}  ({len(out)} segments)")

    meta = {
        "model": model_name,
        "device": device,
        "compute_type": compute,
        "language": info.language,
        "language_probability": round(info.language_probability or 0, 3),
        "audio_duration_s": round(info.duration, 2),
        "segments": len(out),
    }
    log(f"transcribed {len(out)} segments, language={info.language}")
    return out, meta


def write_transcript_files(segs: list[Segment], out: Path, meta: dict) -> None:
    (out / "transcript.json").write_text(
        json.dumps({"meta": meta, "segments": [asdict(s) for s in segs]},
                   indent=2, ensure_ascii=False),
        encoding="utf-8")

    srt = []
    for i, s in enumerate(segs, 1):
        srt.append(f"{i}\n{srt_time(s.start)} --> {srt_time(s.end)}\n{s.text}\n")
    (out / "transcript.srt").write_text("\n".join(srt), encoding="utf-8")

    vtt = ["WEBVTT", ""]
    for s in segs:
        vtt.append(f"{vtt_time(s.start)} --> {vtt_time(s.end)}")
        vtt.append(s.text)
        vtt.append("")
    (out / "transcript.vtt").write_text("\n".join(vtt), encoding="utf-8")

    lines = [f"# Transcript - {meta.get('source_name', '')}", ""]
    lines.append(f"Model `{meta['model']}` - language `{meta['language']}` - "
                 f"{len(segs)} segments - {ts(meta['audio_duration_s'])} long.")
    lines.append("")
    # group into ~30s paragraphs so it reads as prose but stays anchored
    bucket, bucket_start = [], None
    for s in segs:
        if bucket_start is None:
            bucket_start = s.start
        bucket.append(s.text)
        if s.end - bucket_start >= 30:
            lines.append(f"**[{ts(bucket_start)}]** " + " ".join(bucket))
            lines.append("")
            bucket, bucket_start = [], None
    if bucket:
        lines.append(f"**[{ts(bucket_start)}]** " + " ".join(bucket))
        lines.append("")
    (out / "TRANSCRIPT.md").write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------- #
# stage 3 - frames
# --------------------------------------------------------------------------- #

@dataclass
class Frame:
    t: float
    file: str
    reason: str
    ocr_file: str | None = None
    ocr_chars: int = 0


def detect_scene_times(video: Path, threshold: float) -> list[float]:
    """Single decode pass; returns timestamps where the picture changed a lot."""
    log(f"scanning for scene changes (threshold {threshold}) - one full decode pass")
    cp = run([
        "ffmpeg", "-v", "info", *INPUT_GUARD, "-i", str(video),
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-an", "-f", "null", "-",
    ])
    times = [float(m) for m in re.findall(r"pts_time:([0-9.]+)", cp.stderr)]
    log(f"  {len(times)} scene changes detected")
    return times


def build_frame_times(duration: float, scenes: list[float], interval: float,
                      min_gap: float, max_frames: int) -> tuple[list[tuple[float, str]], bool]:
    """Scene changes (high value) + a fixed grid (guarantees coverage)."""
    if interval <= 0 or max_frames < 1:
        raise ValueError("interval must be > 0 and max_frames must be >= 1")
    cand: list[tuple[float, str]] = [(t, "scene") for t in scenes]
    t = 0.0
    while t < duration:
        cand.append((t, "interval"))
        t += interval
    cand.sort(key=lambda x: (x[0], x[1] != "scene"))

    kept: list[tuple[float, str]] = []
    for tt, why in cand:
        if tt > duration - 0.3:
            continue
        if kept and tt - kept[-1][0] < min_gap:
            continue
        kept.append((tt, why))

    capped = len(kept) > max_frames
    if capped:
        step = len(kept) / max_frames
        kept = [kept[int(i * step)] for i in range(max_frames)]
        log(f"  capped to {max_frames} frames (--max-frames)")
    return kept, capped


def extract_frames(video: Path, times: list[tuple[float, str]], frames_dir: Path,
                   width: int, quality: int, dedupe: int,
                   force_every: float) -> list[Frame]:
    """Dedupe drops near-identical neighbours, but never opens a gap larger than
    force_every - otherwise a mostly-static screen recording collapses to a
    handful of frames and whole minutes go unrepresented."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    log(f"extracting {len(times)} frames at {width}px wide "
        f"(dedupe<={dedupe}/256, forced keep every {force_every:g}s)")
    out: list[Frame] = []
    prev_hash = None
    last_kept = None
    dropped = 0

    for i, (t, why) in enumerate(times, 1):
        name = f"{ts_file(t)}.jpg"
        dest = frames_dir / name
        cp = run([
            "ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", *INPUT_GUARD, "-i", str(video),
            "-frames:v", "1", "-vf", f"scale={width}:-2:flags=lanczos",
            "-q:v", str(quality), str(dest),
        ])
        if cp.returncode != 0 or not dest.exists():
            continue

        forced = last_kept is None or (t - last_kept) >= force_every
        if dedupe > 0 and not forced:
            h = dhash(dest)
            if prev_hash is not None and hamming(h, prev_hash) <= dedupe:
                dest.unlink(missing_ok=True)
                dropped += 1
                continue
            prev_hash = h
        elif dedupe > 0:
            prev_hash = dhash(dest)

        last_kept = t
        out.append(Frame(round(t, 2), f"frames/{name}", why))
        if i % 25 == 0:
            log(f"  ... {i}/{len(times)} ({len(out)} kept, {dropped} near-duplicates dropped)")

    log(f"kept {len(out)} frames, dropped {dropped} near-duplicates")
    return out


def dhash(path: Path, size: int = 16) -> int:
    """Difference hash - cheap perceptual fingerprint. 16x16 resolves
    UI-level changes that an 8x8 hash smooths away."""
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("L").resize((size + 1, size), Image.LANCZOS)
        px = im.tobytes()
    bits = 0
    for row in range(size):
        base = row * (size + 1)
        for col in range(size):
            bits = (bits << 1) | (px[base + col] > px[base + col + 1])
    return bits


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


# --------------------------------------------------------------------------- #
# stage 4 - OCR
# --------------------------------------------------------------------------- #

NOISE = re.compile(r"^[\W_]{0,}$")


def clean_ocr(raw: str) -> str:
    lines = []
    for ln in raw.splitlines():
        ln = ln.strip()
        ln = re.sub(r"[ \t]{2,}", "  ", ln)
        if len(ln) < 2 or NOISE.match(ln):
            continue
        letters = sum(c.isalnum() for c in ln)
        if letters < max(2, len(ln) * 0.4):      # mostly garbage characters
            continue
        lines.append(ln)
    # collapse runs of identical lines
    out = []
    for ln in lines:
        if not out or out[-1] != ln:
            out.append(ln)
    return "\n".join(out)


def ocr_frames(frames: list[Frame], out_dir: Path, tesseract: str, lang: str,
               psm: int = 6) -> None:
    ocr_dir = out_dir / "ocr"
    ocr_dir.mkdir(parents=True, exist_ok=True)
    log(f"OCR on {len(frames)} frames using {tesseract}")
    for i, f in enumerate(frames, 1):
        img = out_dir / f.file
        stem = Path(f.file).stem
        cp = run([tesseract, str(img), "stdout", "--psm", str(psm), "-l", lang])
        text = clean_ocr(cp.stdout or "")
        if text:
            (ocr_dir / f"{stem}.txt").write_text(text, encoding="utf-8")
            f.ocr_file = f"ocr/{stem}.txt"
            f.ocr_chars = len(text)
        if i % 25 == 0:
            log(f"  ... {i}/{len(frames)}")
    got = sum(1 for f in frames if f.ocr_chars)
    log(f"OCR produced text for {got}/{len(frames)} frames")


def read_ocr(out_dir: Path, f: Frame) -> str:
    if not f.ocr_file:
        return ""
    p = out_dir / f.ocr_file
    return p.read_text(encoding="utf-8") if p.exists() else ""


# --------------------------------------------------------------------------- #
# stage 5 - storyboard contact sheets
# --------------------------------------------------------------------------- #

def storyboard(frames: list[Frame], out_dir: Path, cols: int = 4, rows: int = 4,
               cell_w: int = 380) -> list[str]:
    from PIL import Image, ImageDraw, ImageFont
    sheet_dir = out_dir / "storyboard"
    sheet_dir.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.truetype("arialbd.ttf", 20)
    except OSError:
        font = ImageFont.load_default()

    per = cols * rows
    pad, label_h = 6, 26
    made: list[str] = []

    for n, start in enumerate(range(0, len(frames), per), 1):
        chunk = frames[start:start + per]
        cell_h = None
        tiles = []
        for f in chunk:
            with Image.open(out_dir / f.file) as im:
                im = im.convert("RGB")
                h = max(1, round(cell_w * im.height / im.width))
                tiles.append(im.resize((cell_w, h), Image.LANCZOS))
                cell_h = h
        if not tiles:
            break
        sheet_w = cols * cell_w + (cols + 1) * pad
        sheet_h = rows * (cell_h + label_h) + (rows + 1) * pad
        sheet = Image.new("RGB", (sheet_w, sheet_h), (16, 16, 20))
        d = ImageDraw.Draw(sheet)
        for i, (tile, f) in enumerate(zip(tiles, chunk)):
            r, c = divmod(i, cols)
            x = pad + c * (cell_w + pad)
            y = pad + r * (cell_h + label_h + pad)
            sheet.paste(tile, (x, y))
            d.rectangle([x, y + cell_h, x + cell_w, y + cell_h + label_h],
                        fill=(30, 30, 38))
            d.text((x + 6, y + cell_h + 4), f"{ts(f.t)}  {f.file.split('/')[-1]}",
                   fill=(235, 235, 245), font=font)
        name = f"sheet-{n:02d}.jpg"
        sheet.save(sheet_dir / name, quality=88)
        made.append(f"storyboard/{name}")
    log(f"built {len(made)} storyboard sheet(s)")
    return made


# --------------------------------------------------------------------------- #
# stage 6 - TIMELINE.md (the artifact that matters)
# --------------------------------------------------------------------------- #

def write_timeline(out_dir: Path, info: dict, segs: list[Segment],
                   frames: list[Frame], sheets: list[str],
                   ocr_cap: int, capped: bool = False, max_frames: int = 400,
                   spacing: float = 0.0, interval: float = 15.0) -> None:
    events: list[tuple[float, int, str]] = []

    for f in frames:
        block = [f"[{ts(f.t)}] FRAME   {f.file}   ({f.reason})"]
        text = read_ocr(out_dir, f)
        if text:
            shown = text if len(text) <= ocr_cap else text[:ocr_cap] + "\n  ...[truncated, full text in " + f.ocr_file + "]"
            body = "\n".join("            " + ln for ln in shown.splitlines())
            block.append("            SCREEN TEXT:")
            block.append(body)
        events.append((f.t, 0, "\n".join(block)))

    for s in segs:
        events.append((s.start, 1, f"[{ts(s.start)}] SPEECH  {s.text}"))

    events.sort(key=lambda e: (e[0], e[1]))

    head = [
        f"# Timeline - {info['name']}",
        "",
        f"- Source: `{info['path']}`",
        f"- Duration: **{ts(info['duration_s'])}** ({info['duration_s']:.0f}s), "
        f"{info['video']['width']}x{info['video']['height']} @ {info['video']['fps']}fps",
        f"- {len(segs)} speech segments, {len(frames)} frames, "
        f"{sum(1 for f in frames if f.ocr_chars)} frames with on-screen text",
        "",
        "One chronological stream. `SPEECH` is what was said, `FRAME` is a still image you "
        "can open in any image viewer or give to an AI that reads images, `SCREEN TEXT` is "
        "OCR of that still.",
        "",
    ]
    if sheets:
        head.append("Skim first, then zoom in: " +
                    ", ".join(f"`{s}`" for s in sheets))
        head.append("")
    head.append("---")
    head.append("")
    if capped:
        head.insert(5, f"- Frames were capped at {max_frames} (--max-frames), so they are about {spacing:.1f}s apart on average; raise --max-frames for full {interval:g}s coverage.")

    body = ["```"]
    for _, _, text in events:
        body.append(text)
    body.append("```")

    (out_dir / "TIMELINE.md").write_text("\n".join(head + body), encoding="utf-8")
    log("wrote TIMELINE.md")


README = """# {name} - decomposed for AI reading

An LLM cannot open a video or hear audio. This folder is that video turned into
text and stills, with timestamps as the shared key.

## Read in this order

1. **`TIMELINE.md`** - the whole video as one chronological stream: speech,
   frame references, and OCR of on-screen text. Start here. It is plain text,
   so grep it.
2. **`storyboard/sheet-*.jpg`** - {nsheets} contact sheet(s), 16 stills each with
   timestamps burned in. Open these to see the shape of the video in a few
   images, then pick the moments worth a closer look.
3. **`frames/HH-MM-SS.jpg`** - {nframes} full stills, {width}px wide (sized so a
   vision model does not downsample away the on-screen text). The filename *is*
   the timestamp. Open the ones the timeline pointed you at.
4. **`ocr/HH-MM-SS.txt`** - complete on-screen text per frame, untruncated.
5. **`TRANSCRIPT.md`** - speech only, as prose, with `[hh:mm:ss]` anchors.
6. **`transcript.json`** - segments with word-level timings. Use for precise
   quoting or to build clips.
7. **`transcript.srt` / `.vtt`** - drop back onto the video in any player.
8. **`index.json`** - the manifest: every frame, its timestamp, why it was
   picked, whether it has OCR text.

## How to actually "watch" it

- To answer *what happened*: read `TIMELINE.md` end to end. It is ~{tl_kb} KB.
- To answer *what did that screen say*: grep `ocr/` or `TIMELINE.md`, the hit's
  timestamp gives you the frame filename directly.
- To answer *what did it look like at 14:32*: open `frames/00-14-32.jpg`, or the
  nearest timestamp in `index.json`.
- Frames are sampled at scene changes plus a fixed {interval}s grid, then
  near-identical neighbours are dropped. {coverage_note}

## Regenerate / adjust

```
python video2ai.py "{src}" --interval 10 --scene 0.08 --model medium.en
```
"""


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #

def default_out_root() -> Path:
    """The checkout folder when run from one, else the current folder (pip or pipx install)."""
    here = Path(__file__).resolve().parent
    return here if (here / "video2ai.cmd").exists() else Path.cwd()


def validate_args(args: argparse.Namespace) -> str | None:
    checks = [
        (not math.isfinite(args.interval) or args.interval <= 0,
         "--interval must be finite and greater than 0"),
        (args.min_gap < 0, "--min-gap must be at least 0"),
        (args.max_frames < 1, "--max-frames must be at least 1"),
        (not math.isfinite(args.scene) or not 0 <= args.scene <= 1,
         "--scene must be finite and between 0 and 1"),
        (not 16 <= args.width <= 7680, "--width must be between 16 and 7680"),
        (not 2 <= args.quality <= 31, "--quality must be between 2 and 31"),
        (args.threads < 1, "--threads must be at least 1"),
        (not 0 <= args.dedupe <= 256, "--dedupe must be between 0 and 256"),
        (args.ocr_cap < 0, "--ocr-cap must be at least 0"),
        (not re.fullmatch(r"[A-Za-z0-9_+]{1,64}", args.ocr_lang),
         "--ocr-lang must contain only letters, digits, underscores, or plus signs"),
    ]
    return next((message for invalid, message in checks if invalid), None)


def transcribe_to_files(video: Path, out: Path, args: argparse.Namespace,
                        info: dict) -> tuple[list[Segment], dict]:
    wav = out / "audio16k.wav"
    try:
        if not wav.exists():
            extract_audio(video, wav)
        dev = args.device
        if dev == "auto":
            dev = "cuda" if cuda_available() else "cpu"
        segs, tmeta = transcribe(wav, args.model, dev, args.lang, args.threads)
        tmeta["source_name"] = info["name"]
        write_transcript_files(segs, out, tmeta)
        return segs, tmeta
    finally:
        if not args.keep_wav:
            wav.unlink(missing_ok=True)

def main() -> None:
    ap = argparse.ArgumentParser(
        description="Turn a video into text + stills an LLM can read.")
    ap.add_argument("video")
    ap.add_argument("--record-path", action="store_true",
                    help="write the video's full path into TIMELINE.md and index.json; by default only its file name")
    ap.add_argument("--out", help="output dir (default: out/<video name> next to video2ai.py, or in the "
                         "current folder when installed with pip or pipx)")
    ap.add_argument("--model", default="small.en",
                    help="whisper model: tiny.en, base.en, small.en, medium.en, "
                         "large-v3 (default small.en)")
    ap.add_argument("--device", default="auto", choices=["cpu", "cuda", "auto"],
                    help="auto = GPU when ctranslate2 sees one, else cpu; cuda falls "
                         "back to cpu on any CUDA error")
    ap.add_argument("--lang", default=None, help="force language, e.g. en")
    ap.add_argument("--ocr-lang", default="eng",
                    help="Tesseract language code(s), e.g. eng, deu, eng+fra; the language data must be installed")
    ap.add_argument("--threads", type=int, default=max(2, (os.cpu_count() or 4) // 2),
                    help="CPU threads for transcription. MKL scratch memory scales "
                         "with this - lower it on a memory-starved box")
    ap.add_argument("--scene", type=float, default=0.04,
                    help="scene-change sensitivity 0-1, lower = more frames. "
                         "Screen recordings change subtly - 0.04 or less; "
                         "for camera footage 0.2+ is plenty")
    ap.add_argument("--interval", type=float, default=15.0,
                    help="guaranteed sampling interval in seconds - this, not "
                         "scene detection, is what guarantees coverage")
    ap.add_argument("--min-gap", type=float, default=2.5,
                    help="minimum seconds between kept frames")
    ap.add_argument("--max-frames", type=int, default=400)
    ap.add_argument("--width", type=int, default=1568,
                    help="frame width; 1568 matches vision-model max, keeps text legible")
    ap.add_argument("--quality", type=int, default=3, help="JPEG q, 2=best 31=worst")
    ap.add_argument("--dedupe", type=int, default=10,
                    help="perceptual-hash distance (of 256) below which a frame is a "
                         "duplicate; 0=off. Never overrides --interval coverage")
    ap.add_argument("--ocr-cap", type=int, default=1400,
                    help="max OCR chars inlined per frame in TIMELINE.md")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--no-sheet", action="store_true")
    ap.add_argument("--skip-transcribe", action="store_true")
    ap.add_argument("--skip-frames", action="store_true")
    ap.add_argument("--keep-wav", action="store_true")
    args = ap.parse_args()
    msg = validate_args(args)
    if msg:
        ap.error(msg)

    video = Path(args.video).expanduser().resolve()
    if not video.exists():
        sys.exit(f"no such file: {video}")
    if not video.is_file():
        sys.exit(f"not a file: {video}")
    if not (find_tool("ffmpeg") and find_tool("ffprobe")):
        sys.exit("ffmpeg and ffprobe must be on PATH")

    out = Path(args.out).resolve() if args.out else \
        default_out_root() / "out" / safe_name(video.stem)
    out.mkdir(parents=True, exist_ok=True)
    log(f"source: {video}")
    log(f"output: {out}")

    info = probe(video, record_path=args.record_path)
    log(f"{ts(info['duration_s'])}, {info['video']['width']}x{info['video']['height']} "
        f"@ {info['video']['fps']}fps, audio={'yes' if info['has_audio'] else 'NO'}")

    # ---- transcript
    segs: list[Segment] = []
    tmeta: dict = {}
    tj = out / "transcript.json"
    if args.skip_transcribe and tj.exists():
        d = json.loads(tj.read_text(encoding="utf-8"))
        tmeta = d["meta"]
        segs = [Segment(**s) for s in d["segments"]]
        log(f"reusing existing transcript ({len(segs)} segments)")
    elif info["has_audio"] and not args.skip_transcribe:
        segs, tmeta = transcribe_to_files(video, out, args, info)
    else:
        log("no audio track - skipping transcription")

    # ---- frames
    frames: list[Frame] = []
    sheets: list[str] = []
    frames_capped = False
    effective_spacing_s = 0.0
    idx = out / "index.json"
    if args.skip_frames and idx.exists():
        frames = [Frame(**f) for f in json.loads(idx.read_text(encoding="utf-8"))["frames"]]
        if not all(reused_frame_ok(f) for f in frames):
            sys.exit(f"{idx} names files outside frames/ and ocr/; delete it and run again")
        log(f"reusing existing {len(frames)} frames")
    elif not args.skip_frames:
        scenes = detect_scene_times(video, args.scene)
        times, frames_capped = build_frame_times(info["duration_s"], scenes, args.interval,
                                                 args.min_gap, args.max_frames)
        effective_spacing_s = round(info["duration_s"] / len(times), 1) if times else 0.0
        frames = extract_frames(video, times, out / "frames", args.width,
                                args.quality, args.dedupe, args.interval)
        tess = None if args.no_ocr else find_tesseract()
        if tess:
            ocr_frames(frames, out, tess, args.ocr_lang)
        elif not args.no_ocr:
            log("WARNING tesseract not found - skipping OCR "
                "(winget install tesseract-ocr.tesseract)")

    if frames and not args.no_sheet:
        sheets = storyboard(frames, out)

    # ---- manifest + docs
    (out / "index.json").write_text(json.dumps({
        "source": info,
        "transcript": tmeta,
        "frames": [asdict(f) for f in frames],
        "storyboard": sheets,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "settings": {**{k: v for k, v in vars(args).items()
                        if k != "video" and (k != "out" or args.record_path)},
                     "frames_capped": frames_capped,
                     "effective_spacing_s": effective_spacing_s},
    }, indent=2), encoding="utf-8")

    write_timeline(out, info, segs, frames, sheets, args.ocr_cap,
                   frames_capped, args.max_frames, effective_spacing_s, args.interval)

    tl_kb = max(1, (out / "TIMELINE.md").stat().st_size // 1024)
    (out / "README.md").write_text(README.format(
        name=info["name"], nsheets=len(sheets), nframes=len(frames),
        width=args.width, tl_kb=tl_kb, interval=int(args.interval),
        coverage_note=(f"Frames were capped at {args.max_frames} (--max-frames), so they are about {effective_spacing_s:.1f}s apart on average; raise --max-frames for full {args.interval:g}s coverage."
                       if frames_capped else f"Nothing over {int(args.interval)}s is unrepresented."),
        src=video.name,
    ), encoding="utf-8")

    log("done")
    print()
    print(f"  {out}")
    print(f"  TIMELINE.md     {tl_kb} KB  <- give this to the AI first")
    print(f"  frames/         {len(frames)} stills")
    print(f"  storyboard/     {len(sheets)} sheets")
    print(f"  transcript.*    {len(segs)} segments")


if __name__ == "__main__":
    main()
