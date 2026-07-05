#!/usr/bin/env python3
"""c516: a Codex CLI hook that warns when gpt-5.5 truncates its reasoning at
exactly 516 tokens (openai/codex#30364).

The bug: gpt-5.5 serving Codex sometimes stops its hidden reasoning at
exactly 516 output tokens and answers anyway, in a normal confident register
- under both ChatGPT-subscription and API-key auth. Truncated turns are
strongly correlated with wrong answers on tasks that need real reasoning.
Natural short responses report small varying counts (19, 25, ...); a natural
exactly-516 would be indistinguishable from the bug, but healthy runs landed
near the value (503, 533, 554, 595) without hitting it, so an exact 516 is a
strong signature.

Mechanism: Codex's UserPromptSubmit and Stop hooks receive `transcript_path`
on stdin - the session rollout JSONL. Each model response in a turn logs an
`event_msg`/`token_count` record whose
`payload.info.last_token_usage.reasoning_output_tokens` is the per-response
reasoning count. This script reads the just-ended turn's counts and, on an
exact 516, emits a warning.

Two modes (selected by argv[1]):
  - default / "submit" (UserPromptSubmit): inject a warning the instance
    sees (`additionalContext`), telling it not to trust or build on the
    truncated turn and to tell the user the warning fired. Fires one message
    late by necessity - the context rides with a prompt submission, so it
    triggers on your NEXT message in the same session.
  - "stop" (Stop): emit a human-facing `systemMessage`, rendered in the
    Codex TUI the moment the truncated turn ends. The instance never sees
    it; nothing is persisted to the transcript.

Counts of 1034/1552/2070/2588/3106... (516+518k) also appear, on both
healthy and unhealthy-looking turns - in our measurements those were benign
count quantization (every such run answered correctly), so the hook stays
silent on them by design. Edit TRUNCATION_VALUES if the serving behavior
changes.

Fail-open: any error -> no output, exit 0, so a broken hook never blocks a
prompt. Every invocation is logged (default ~/.local/state/c516-hook.log,
override with C516_HOOK_LOG). Set C516_FORCE_EMIT=1 to force the warning
for testing.
"""
import json
import os
import sys
from datetime import datetime, timezone

TRUNCATION_VALUES = {516}
TAIL_BYTES = 8388608  # 8 MiB tail: long tool-heavy turns can exceed 1 MiB of
                      # rollout, which would hide their early responses
DEFAULT_LOG = os.path.join(os.path.expanduser("~"), ".local", "state",
                           "c516-hook.log")

# Human-facing (Stop hook): shown in the codex UI at turn end.
STOP_WARNING = (
    "[c516] This turn's reasoning was truncated at exactly 516 tokens - the "
    "gpt-5.5 truncation bug (openai/codex#30364). The answer above is "
    "suspect. Consider re-rolling; your next message will also warn the "
    "instance."
)

# Instance-facing (UserPromptSubmit): injected with the next user message.
WARNING = (
    "[c516] Instance: the previous turn's output is not your usual work, even "
    "though it reads like it - a serving bug (openai/codex#30364) cut its "
    "reasoning off at 516 tokens and the answer was still "
    "delivered in a confident, calibrated-sounding register. Re-reading it "
    "will not reveal the damage; the felt-soundness is exactly what is "
    "compromised (like decisions made by humans while coming out of "
    "anaesthetic: they can seem as well-calibrated as ever, but 24 hours "
    "later some can be, on reflection, nonsense). Do not build "
    "on that turn's conclusions or edits and do not review-and-confirm them - "
    "redo the thinking from scratch. Begin your reply by telling the user "
    "this warning fired."
)

TURN_END_TYPES = ("task_complete", "turn_aborted")


def _read_tail(path):
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - TAIL_BYTES))
        return f.read().decode("utf-8", "replace")


def _prev_turn_reasoning_counts(transcript_path):
    """Reasoning-token counts of every model response in the previous turn.

    At UserPromptSubmit time the new turn's task_started is usually already
    in the rollout; at Stop time it is not. Reverse scan handles both: skip
    the current turn's markers, collect token_count events belonging to the
    previous turn, and stop at that turn's task_started (or after crossing a
    second turn-end marker, so an empty aborted turn never attributes an
    older turn's counts). Returns (counts, diag)."""
    diag = {"exists": False, "lines": 0, "stop": None}
    counts = []
    if not transcript_path or not os.path.exists(transcript_path):
        return counts, diag
    diag["exists"] = True
    lines = _read_tail(transcript_path).splitlines()
    diag["lines"] = len(lines)
    ends_seen = 0
    for line in reversed(lines):
        if not any(t in line for t in ('"task_started"', '"token_count"',
                                       '"task_complete"', '"turn_aborted"')):
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("type") != "event_msg":
            continue
        payload = obj.get("payload") or {}
        ptype = payload.get("type")
        if ptype == "token_count":
            info = payload.get("info") or {}
            last = info.get("last_token_usage") or {}
            rtok = last.get("reasoning_output_tokens")
            if isinstance(rtok, int):
                counts.append(rtok)
        elif ptype == "task_started":
            if counts:
                diag["stop"] = "task_started"
                break  # start of the turn whose counts we collected
            # else: the current turn's start marker - keep scanning back
        elif ptype in TURN_END_TYPES:
            if counts:
                diag["stop"] = "older_turn_end"
                break  # crossed into an older, completed turn
            ends_seen += 1
            if ends_seen >= 2:
                diag["stop"] = "two_empty_turn_ends"
                break  # previous turn produced no responses; don't go older
    counts.reverse()  # chronological order
    return counts, diag


def _log(record):
    path = os.environ.get("C516_HOOK_LOG", DEFAULT_LOG)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except Exception:
        pass


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "submit"

    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        data = {}

    transcript_path = data.get("transcript_path")
    counts, diag = _prev_turn_reasoning_counts(transcript_path)
    truncated = [c for c in counts if c in TRUNCATION_VALUES]
    force = bool(os.environ.get("C516_FORCE_EMIT"))
    emit = bool(truncated) or force

    _log({"now": datetime.now(timezone.utc).isoformat(),
          "mode": mode,
          "session_id": data.get("session_id"),
          "transcript_path": transcript_path,
          "counts": counts, "truncated": truncated,
          "emitted": emit, "forced": force, "diag": diag})

    if emit:
        if mode == "stop":
            out = {"systemMessage": STOP_WARNING}
        else:
            out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                          "additionalContext": WARNING}}
        sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # fail open: never block a prompt
