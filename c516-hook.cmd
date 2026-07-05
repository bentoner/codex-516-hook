@echo off
REM c516 hook shim (Windows). Register this file's ABSOLUTE path in
REM ~/.codex/config.toml (see README). %~dp0 resolves to this file's own
REM directory, so hook.py must stay next to it.
REM %1 selects the mode: no arg = UserPromptSubmit (warn instance), "stop" =
REM Stop hook (warn the user via systemMessage in the codex UI at turn end).
python "%~dp0hook.py" %*
