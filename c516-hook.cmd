@echo off
REM c516 hook shim (Windows). Register this file's ABSOLUTE path in
REM ~/.codex/config.toml (see README). %~dp0 resolves to this file's own
REM directory, so hook.py must stay next to it.
REM The Stop-hook registration passes "stop"; other modes are ignored.
python "%~dp0hook.py" %*
