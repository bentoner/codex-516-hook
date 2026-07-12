#!/usr/bin/env bash
# c516 hook shim (macOS/Linux). Register this file's ABSOLUTE path in
# ~/.codex/config.toml (see README). hook.py must stay next to it.
# The Stop-hook registration passes "stop"; other modes are ignored.
exec python3 "$(dirname "$0")/hook.py" "$@"
