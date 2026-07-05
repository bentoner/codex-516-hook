#!/usr/bin/env bash
# c516 hook shim (macOS/Linux). Register this file's ABSOLUTE path in
# ~/.codex/config.toml (see README). hook.py must stay next to it.
# $1 selects the mode: no arg = UserPromptSubmit (warn instance), "stop" =
# Stop hook (warn the user via systemMessage in the codex UI at turn end).
exec python3 "$(dirname "$0")/hook.py" "$@"
