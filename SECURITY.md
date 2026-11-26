# Security

## What it protects

- `ffmpeg` and `ffprobe` receive an argument list and never run through a shell.
- Programs resolve only from absolute folders in `PATH`.
- Inputs are local files (`-protocol_whitelist file`); playlists and scripts are refused.
- Output folder names are sanitised.
- Reused `index.json` files may name files only under `frames/` and `ocr/`.

## What it does not protect

Video decoders are complex. Keep `ffmpeg` and Tesseract updated, and handle videos from strangers with care.

## Network

The only network use is downloading the speech model from Hugging Face on first run.

## Reporting

Report privately to https://jamesmulroy.com, or use GitHub private vulnerability reporting on github.com/JamesDMulroy/video2ai.
