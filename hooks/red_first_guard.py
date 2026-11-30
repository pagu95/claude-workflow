#!/usr/bin/env python3
"""PreToolUse hook (matcher: Edit|Write|MultiEdit): test-first check for builder subagents (L38).

A builder that edits source before it has seen a test fail builds on a guess. Inside a subagent
(the event carries `agent_id`; the main thread always passes) the first edit to each SOURCE file
is blocked once with a message to write the test and see it fail first. The same edit sent again
passes (the file may have no testable behaviour) and is logged as a resend. Once the agent is
`red` (a failing test run was seen; set by a later task, today it only comes from state) edits
pass and are logged with `fired: null`.

Never triggers on non-code files, test files (these arm the agent instead), test helpers and
fixtures, config files, type declarations, seed scripts and migrations.

State: one JSON file per agent at <STATE>/<session>/<agent>.json with `armed`, `red`, `seen`,
`blocked`. Log: <STATE>/runs.jsonl. Blocks with exit 2 and a message on stderr. Bad input,
unreadable state or any error exits 0.
"""
import datetime
import json
import os
import re
import shutil
import sys
import time

STATE = os.environ.get("CLAUDE_RED_FIRST_GUARD_STATE") or os.path.join(
    os.path.expanduser("~"), ".claude", "red-first-guard")
KEEP_DAYS = 7
EDIT_TOOLS = ("Edit", "Write", "MultiEdit")

CMD_START = r"(?:^|[;&|\n(])\s*(?:\w+=\S*\s+)*(?:(?:timeout|time)\s+(?:\d+\s+)?)?"
TEST_CMD = re.compile(CMD_START + r"(?:(?:python3?|py)(?:\s+-\w+)*\s+-m\s+|(?:npx|bunx|pnpx|uv run|poetry run)\s+)?"
                      r"(pytest|jest|vitest|mocha|go test|cargo test|unittest|node --test|deno test|playwright test"
                      r"|ng test|karma|(?:npm|pnpm|yarn|bun)(?: run)? test)\b")
FAIL_TEXT = re.compile(r"\b[1-9]\d* (failed|failing)\b|\bFAILED\b|\bFAIL\b|[✕✖]|(?:ℹ|#) fail [1-9]")
TEST_FILE = re.compile(r"(^|[/\\])(tests?|__tests__)[/\\]|(^|[/\\])test_[^/\\]*$|_test\.\w+$|\.(test|spec)\.\w+$")
SOURCE_EXT = re.compile(r"\.(py|js|mjs|cjs|jsx|ts|tsx|go|rs|java|kt|rb|cs|php|swift|vue|svelte|sh)$")
# Not worth a failing test first: helpers and fixtures, config, type declarations, seeds, migrations.
EXEMPT = re.compile(r"(^|/)(fixtures|__fixtures__|helpers|mocks|__mocks__|migrations)(/|$)"
                    r"|\.config\.|\.d\.ts$|(^|/)[^/]*seed[^/]*$", re.IGNORECASE)

MESSAGE = ("Blocked (L38): write the test and see it fail first; if this file has no testable "
           "behaviour, resend the edit.")


def clean(value):
    return re.sub(r"[^A-Za-z0-9-]", "", value or "") or "unknown"


def norm(path):
    """Strip quotes, use `/`, lower-case the drive letter only."""
    path = str(path).strip().strip("\"'").replace("\\", "/")
    if re.match(r"^[A-Za-z]:", path):
        path = path[0].lower() + path[1:]
    return path


def resolve(path, cwd):
    """Absolute normalized path; a relative one is resolved against the event's cwd."""
    path = norm(path)
    if cwd and not re.match(r"^([a-z]:)?/", path):
        path = norm(cwd).rstrip("/") + "/" + path
    parts = []
    for seg in path.split("/"):
        if seg == "..":
            if len(parts) > 1:
                parts.pop()
        elif seg != ".":
            parts.append(seg)
    return "/".join(parts)


def new_state():
    return {"armed": False, "red": False, "seen": [], "blocked": []}


def decide(state, event):
    """Pure rule. Returns (state, verdict); verdict is None, "block", "resend" or "pass-red".

    None means pass with nothing to log. `state["red"]` is the place a later task sets once a
    failing test run has been seen."""
    state = dict(new_state(), **(state or {}))
    tool_input = event.get("tool_input") or {}
    raw = tool_input.get("file_path")
    if event.get("tool_name") not in EDIT_TOOLS or not isinstance(raw, str) or not raw:
        return state, None
    path = resolve(raw, event.get("cwd"))
    if TEST_FILE.search(path):
        state["armed"] = True
        return state, None
    if not SOURCE_EXT.search(path) or EXEMPT.search(path) or path in state["seen"]:
        return state, None
    if state["red"]:
        state["seen"].append(path)
        return state, "pass-red"
    if path in state["blocked"]:
        state["seen"].append(path)
        return state, "resend"
    state["blocked"].append(path)
    return state, "block"


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    return data if isinstance(data, dict) else None


def log_fired(session, agent, fired, path):
    """One line per source edit that was decided, so retro can count blocks and resends."""
    try:
        with open(os.path.join(STATE, "runs.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": datetime.datetime.now(datetime.timezone.utc).isoformat()[:19],
                                "session": session, "agent": agent, "fired": fired,
                                "path": path}) + "\n")
        cutoff = time.time() - KEEP_DAYS * 86400
        for name in os.listdir(STATE):
            folder = os.path.join(STATE, name)
            if os.path.isdir(folder) and os.path.getmtime(folder) < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
    except OSError:
        pass


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(event, dict) or event.get("hook_event_name") != "PreToolUse" \
            or event.get("tool_name") not in EDIT_TOOLS or not event.get("agent_id"):
        return 0
    if not isinstance(event.get("tool_input"), dict):
        return 0
    session, agent = clean(event.get("session_id")), clean(event.get("agent_id"))
    file = os.path.join(STATE, session, agent + ".json")
    try:
        before = load(file)
    except (OSError, ValueError):
        return 0
    state, verdict = decide(before, event)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with open(file, "w", encoding="utf-8") as f:
        json.dump(state, f)
    if verdict is None:
        return 0
    path = (state["blocked"] if verdict == "block" else state["seen"])[-1]
    log_fired(session, agent, {"block": "block", "resend": "resend"}.get(verdict), path)
    if verdict == "block":
        print(MESSAGE, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)       # a guard must never break a tool call
