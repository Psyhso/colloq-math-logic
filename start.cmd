@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
    echo Install uv from https://docs.astral.sh/uv/ and reopen this file.
    pause
    exit /b 1
)
uv run --locked python start.py
if errorlevel 1 (
    echo Could not start the verifier. See the error above.
    pause
    exit /b 1
)
