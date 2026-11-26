@echo off
rem video2ai - decompose a video into text + stills an LLM can read.
rem   video2ai "path\to\Some Video.mkv" [extra flags]
rem Output lands in the "out" folder next to video2ai.py.
setlocal
rem never run a python.exe planted in the current folder
set NoDefaultCurrentDirectoryInExePath=1
where python >nul 2>nul
if not errorlevel 1 (
  set "PY=python"
) else (
  where py >nul 2>nul
  if not errorlevel 1 (
    set "PY=py -3"
  ) else (
    echo Python 3.10+ not found: install it from python.org
    exit /b 1
  )
)
%PY% "%~dp0video2ai.py" %*
