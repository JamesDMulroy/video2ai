# video2ai

**video2ai turns a video into a transcript, timestamped still frames and the text shown on screen, so an AI model that cannot watch video can still "see" it.**

AI assistants such as Claude and Codex take text and images, not video or audio. video2ai
takes the video apart into text and pictures that share one clock, then writes a single
`TIMELINE.md` that reads like the video in order: what was said, what the screen showed,
and the words on that screen.

It runs on your own computer. Nothing is uploaded anywhere.

## See it work

These are real outputs from running this tool on a 100-second NASA clip
(see [the example source](#example-source-and-license)). Nothing was edited or typed in by hand.

**1. Each moment: the picture, the words on screen, and what was said.**

![A frame, the text read from it, and the speech at the same time](images/frame-text-speech.png)

**2. The same, running.** A 25-second walkthrough: the video plays on the left, and the
tool's own `TIMELINE.md` fills in on the right, line by line, as the video reaches each
moment ([`images/walkthrough.mp4`](images/walkthrough.mp4)).

**3. A skim sheet.** `storyboard/sheet-*.jpg` puts 16 frames on one image with timestamps
burned in, so an AI (or you) can see the shape of a video in one look:

![Storyboard contact sheet](examples/astronaut-hand-signals/storyboard/sheet-01.jpg)

**4. It is honest about its limits.** On camera footage there is little text to read, so
the OCR sometimes returns noise, and the tool leaves that in rather than hiding it
([second example](images/frame-text-speech-2.png)). Title cards and captions read cleanly.

The real, complete text outputs are in [`examples/astronaut-hand-signals/`](examples/astronaut-hand-signals/):
[`TIMELINE.md`](examples/astronaut-hand-signals/TIMELINE.md),
[`TRANSCRIPT.md`](examples/astronaut-hand-signals/TRANSCRIPT.md),
`transcript.srt` and the per-frame `ocr/` text. (The full-size `frames/` are left out to
keep this repo small; running the tool creates them.)
A short excerpt of `TIMELINE.md`:

```
[00:00:07] SPEECH  People on Earth use nonverbal ways to communicate every day,
[00:00:10] FRAME   frames/00-00-10.jpg   (interval)
            SCREEN TEXT:
            PEOPLE USE
            NONVERBAL
            WAYS TO
            COMMUNICATE
[00:00:11] SPEECH  like facial expressions, hand signals, body language, and American Sign Language.
[00:00:20] FRAME   frames/00-00-20.jpg   (scene)
            SCREEN TEXT:
            ASTRONAUTS IN
            SPACE HAVE
            THEIR OWN
            NONVERBAL
            WAY TO
            COMMUNICATE
            TOO!
[00:00:20] SPEECH  Astronauts in space have their own nonverbal way to communicate, too.
```

## Install

You need Python 3.10 or newer and two programs on your PATH:

- **ffmpeg** (includes `ffprobe`): `winget install ffmpeg`, `brew install ffmpeg`, or `apt install ffmpeg`
- **Tesseract** (reads text from images; optional, skip with `--no-ocr`): `winget install tesseract-ocr.tesseract`, `brew install tesseract`, or `apt install tesseract-ocr`

Then the Python libraries:

```
pip install -r requirements.txt
```

Alternatively, install with pipx to get a `video2ai` command:

```
pipx install git+https://git.summitflux.com/summitflux-engineering/video2ai.git
# or from the GitHub mirror:
pipx install git+https://github.com/JamesDMulroy/video2ai.git
```

The first run downloads the speech model (about 500 MB for the default `small.en`) and
caches it.

## Troubleshooting

- If you see `open() got an unexpected keyword argument 'metadata_errors'`, install a
  compatible PyAV version: `pip install "av>=14,<17"`.
- **tesseract not found:** install Tesseract, or use `--no-ocr`.
- **out of memory:** use `--threads 2` or a smaller `--model`.

## Tests

Install the test dependencies and run the suite:

```
pip install pytest pillow
python -m pytest tests -q
```

The ffmpeg tests skip when ffmpeg is not on PATH.

## Use it

```
python video2ai.py "path/to/video.mp4"
```

Output goes to an `out/<video name>/` folder next to `video2ai.py`. Common options:

```
python video2ai.py video.mp4 --model medium.en --interval 15 --scene 0.10
python video2ai.py video.mp4 --no-ocr --skip-transcribe
python video2ai.py video.mp4 --out my-folder --threads 2
```

On Windows, `video2ai.cmd` lets you type `video2ai "video.mp4"` once its folder is on your
PATH, and `video2ai-dragdrop.cmd` converts any videos you drop on it.

| Flag | Default | Use when |
|---|---|---|
| `--interval N` | `15` | Seconds between guaranteed frames. Lower means denser coverage |
| `--scene N` | `0.04` | Scene-change sensitivity, 0 to 1. Lower means more frames. Use about 0.2 for camera footage |
| `--model NAME` | `small.en` | `tiny.en` / `base.en` are faster; `medium.en` / `large-v3` are more accurate |
| `--skip-frames` | | Transcript only; reuse frames already extracted |
| `--skip-transcribe` | | Frames and OCR only |
| `--no-ocr` | | Camera footage with no on-screen text |
| `--ocr-lang CODE` | `eng` | On-screen text in other languages (install the matching Tesseract language data) |
| `--no-sheet` | | Skip the storyboard sheets |
| `--max-frames N` | `400` | Cap the number of frames |
| `--width N` | `1568` | Frame width. Keep it: it is about what vision models keep before downscaling |
| `--threads N` | half your cores | Lower it if memory is tight |
| `--device cpu\|cuda\|auto` | `auto` | Uses an NVIDIA GPU when one is found (needs `pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10"`); any GPU error falls back to CPU |
| `--out DIR` | `out/<name>` | Choose the output folder |
| `--record-path` | off | Write the video's full path into `TIMELINE.md` and `index.json` (by default only its file name) |

## What you get

| Path | What it is |
|---|---|
| `TIMELINE.md` | The main file. Speech, frame references and on-screen text in one chronological stream |
| `README.md` | Per-video "read this first" instructions for the AI |
| `storyboard/sheet-*.jpg` | Contact sheets with timestamps burned in, for skimming |
| `frames/HH-MM-SS.jpg` | Full stills. The filename is the timestamp |
| `ocr/HH-MM-SS.txt` | Complete on-screen text per frame |
| `TRANSCRIPT.md` | Speech as prose with `[hh:mm:ss]` anchors |
| `transcript.json` | Segments with word-level timings |
| `transcript.srt` / `.vtt` | Subtitles you can load back into a video player |
| `index.json` | Manifest of every frame and why it was picked |

`TIMELINE.md` and `index.json` record the source video's path as you gave it.

## Giving it to an AI

Point the assistant at the output folder and say: **read README.md first**. That makes it
go from coarse to fine (storyboard, then timeline, then only the frames that matter)
instead of opening hundreds of images.

| Question | Where it is answered |
|---|---|
| What happened in this video? | Read `TIMELINE.md` end to end |
| What did that screen say? | `grep` in `ocr/`; the timestamp in the hit is the frame filename |
| What did it look like at 14:32? | Open `frames/00-14-32.jpg` |
| What exactly was said about X? | `grep TRANSCRIPT.md`, or `transcript.json` for word timings |

## How it works, and why the defaults are what they are

- **Scene detection alone is not enough on screen recordings.** Screen content changes
  without cuts, so a fixed `--interval` grid guarantees coverage and scene changes add
  frames on top.
- **De-duplication never beats the grid.** Near-identical frames are dropped using a 16x16
  perceptual hash, but a frame is always kept once `--interval` seconds have passed.
- **1568 px wide** keeps small UI text legible for vision models without wasting disk.
- **OCR matters more than speech for screen recordings.** Most of the information is text
  on screen, not narration.
- **Low-memory machines:** the tool caps threads and steps down the Whisper model size
  (`large-v3`, `medium.en`, `small.en`, `base.en`, `tiny.en`) instead of crashing.

Speed is roughly half the video length on a laptop (about 15 minutes for a 30 minute video
on 4 CPU threads with `small.en`). Transcription is the slow part; OCR of full-size frames
is next.

## Example source and license

The example clip is NASA's "How do NASA Astronauts Communicate Nonverbally in Space?"
(NASA Johnson Space Center, 21 April 2022, NASA image library id
`AstronautHandSignals_Final_jsc2022m000120`), first 100 seconds. NASA-created media is not
copyrighted and may be used under
[NASA's media usage guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/);
this is not an endorsement by NASA. The second example ("Surprisingly STEM: Space Tire
Engineer", NASA Glenn, image library id `SurprisinglySTEM_HeatherOravec_Social_jsc2023m000129`)
is used the same way. `examples/make_visuals.py` is the script that drew the side-by-side
images and the walkthrough video from the tool's real output.

## License

MIT. See [LICENSE](LICENSE).
