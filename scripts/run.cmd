@echo off
rem Start the HeroQuest table. Double-click this file (a .ps1 opens in Notepad when double-clicked).
rem Same as scripts\run.ps1: runs the server from the repo's .venv and opens the board in the browser.
rem Extra arguments pass through, e.g.  run.cmd --restore <backup name>
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo No .venv found. First run:  py -3.11 -m venv .venv  and  .venv\Scripts\pip install -e ".[dev]"
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m hqgm --open %*
rem Keep the window open if the server stops with an error, so the message can be read.
if errorlevel 1 pause
