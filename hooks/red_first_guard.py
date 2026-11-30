#!/usr/bin/env python3
"""Hook declared for PreToolUse Edit|Write|MultiEdit, PostToolUse and PostToolUseFailure Bash|PowerShell: test-first check for builder subagents (L38).

A builder that edits source before it has seen a test fail builds on a guess. Inside a subagent
(the event carries `agent_id`; the main thread always passes) the first edit to each SOURCE file
is blocked once with a message to write the test and see it fail first. The same edit sent again
passes (the file may have no testable behaviour) and is logged as a resend. Once the agent is
`red` (the last test command run after a test edit failed; read from the shell result) edits
pass and are logged with `fired: null`. A passing test run clears `red`. Shell results write
state and log nothing.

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
SHELL_TOOLS = ("Bash", "PowerShell")
SHELL_EVENTS = ("PostToolUse", "PostToolUseFailure")

CMD_START = r"(?:^|[;&|\n(])\s*(?:\w+=\S*\s+)*(?:(?:timeout|time)\s+(?:\d+\s+)?)?"
TEST_CMD = re.compile(CMD_START + r"(?:(?:python3?|py)(?:\s+-\w+)*\s+-m\s+|(?:npx|bunx|pnpx|uv run|poetry run)\s+)?"
                      r"(pytest|jest|vitest|mocha|go test|cargo test|unittest|node --test|deno test|playwright test"
                      r"|ng test|karma|(?:npm|pnpm|yarn|bun)(?: run)? test)\b")
FAIL_TEXT = re.compile(r"\b[1-9]\d* (failed|failing)\b|\bFAILED\b|\bFAIL\b|[✕✖]|(?:ℹ|#) fail [1-9]")
TEST_FILE = re.compile(r"(^|[/\\])(tests?|__tests__)[/\\]|(^|[/\\])test_[^/\\]*$|_test\.\w+$|\.(test|spec)\.\w+$")
SOURCE_EXT = re.compile(r"\.(py|js|mjs|cjs|jsx|ts|tsx|go|rs|java|kt|rb|cs|php|swift|vue|svelte|sh)$")
# Not worth a failing test first: helpers and fixtures, config, type declarations, seeds, migrations.
EXEMPT = re.compile(r"(^|/)(fixtures|__fixtures__|__mocks__|test-?utils|test-?helpers|migrations|seeds)/"
                    r"|\.config\.|\.d\.ts$|(^|/)seeds?[-_.][^/]*$", re.IGNORECASE)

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


def within(path, cwd):
    """The part of `path` below `cwd`, so folder names above the checkout never count as tests."""
    base = norm(cwd).rstrip("/") + "/" if cwd else ""
    return path[len(base):] if base and path.startswith(base) else path


def new_state():
    return {"armed": False, "red": False, "seen": [], "blocked": []}


def decide(state, event):
    """Pure rule. Returns (state, verdict); verdict is None, "block", "resend" or "pass-red".

    None means pass with nothing to log. A shell result for a test command sets `state["red"]`
    to armed-and-failed; any other command changes nothing."""
    state = dict(new_state(), **(state or {}))
    tool_input = event.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    if event.get("hook_event_name") in SHELL_EVENTS:
        command = tool_input.get("command")
        if isinstance(command, str) and TEST_CMD.search(command):
            response = event.get("tool_response")
            parts = [event.get("error")]
            if isinstance(response, dict):
                parts += [response.get("stdout"), response.get("stderr")]
            elif isinstance(response, str):
                parts.append(response)
            output = "\n".join(p for p in parts if isinstance(p, str))
            failed = (event.get("hook_event_name") == "PostToolUseFailure"
                      and not event.get("is_interrupt")) or bool(FAIL_TEXT.search(output))
            state["red"] = bool(state["armed"] and failed)
        return state, None
    raw = tool_input.get("file_path")
    if event.get("tool_name") not in EDIT_TOOLS or not isinstance(raw, str) or not raw:
        return state, None
    path = resolve(raw, event.get("cwd"))
    rel = within(path, event.get("cwd"))
    if TEST_FILE.search(rel):
        state["armed"] = True
        return state, None
    if not SOURCE_EXT.search(rel) or EXEMPT.search(rel) or path in state["seen"]:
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
    if not isinstance(event, dict) or not event.get("agent_id"):
        return 0
    name, tool = event.get("hook_event_name"), event.get("tool_name")
    if not ((name == "PreToolUse" and tool in EDIT_TOOLS)
            or (name in SHELL_EVENTS and tool in SHELL_TOOLS)):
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
