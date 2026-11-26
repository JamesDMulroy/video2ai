@echo off
setlocal
rem never run a python.exe planted in the current folder (often the dropped video's folder)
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
    pause
    exit /b 1
  )
)
rem Drag-and-drop / SendTo entry point for video2ai.
rem Drop one or more video files on this file (or use Send To) and it converts each.

if "%~1"=="" (
  echo.
  echo   Drop a video file onto this shortcut, or right-click a video
  echo   and choose:  Send to  ^>  Convert video for AI
  echo.
  pause
  exit /b 1
)

:loop
if "%~1"=="" goto done
echo.
echo ============================================================
rem quoted, so an ampersand or pipe in a file name is printed, not run
echo  Converting: "%~nx1"
echo ============================================================
%PY% "%~dp0video2ai.py" "%~1"
shift
goto loop

:done
echo.
echo ============================================================
echo  Finished. Output is in the "out" folder next to video2ai.py
echo  Hand the folder to Claude/Codex and say: read README.md first
echo ============================================================
echo.
pause
