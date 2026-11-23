# Start the HeroQuest table on Windows. Run from the repo root:  .\scripts\run.ps1
# First time only:  py -3.12 -m venv .venv ; .\.venv\Scripts\pip install -e ".[dev]"
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
& .\.venv\Scripts\python.exe -m hqgm --open @args
