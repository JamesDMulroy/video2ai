@echo off
rem video2ai - decompose a video into text + stills an LLM can read.
rem   video2ai "path\to\Some Video.mkv" [extra flags]
rem Output lands in the "out" folder next to video2ai.py.
python "%~dp0video2ai.py" %*
