@echo off
rem video2ai - decompose a video into text + stills an LLM can read.
rem   video2ai "path\to\Some Video.mkv" [extra flags]
rem Output lands in the "out" folder next to video2ai.py.
setlocal
rem never run a python.exe planted in the current folder
set NoDefaultCurrentDirectoryInExePath=1
python "%~dp0video2ai.py" %*
