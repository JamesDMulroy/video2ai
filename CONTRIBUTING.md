# Contributing

## Setup

Install Python 3.10 or newer and `ffmpeg`, then install the dependencies:

```sh
pip install -r requirements.txt pytest
```

## Checks

Run the test suite:

```sh
python -m pytest tests -q
```

## Rules

- Programs run only through `run()`.
- Do not use a shell to launch programs.
- Validate new flags in `validate_args`.
- Do not put personal paths in code or examples.
- Report security problems privately as described in `SECURITY.md`, never in a public issue.
