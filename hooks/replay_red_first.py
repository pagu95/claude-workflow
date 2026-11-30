#!/usr/bin/env python3
"""Dev tool: replay session transcripts through red_first_guard.decide and count where it would fire.

Usage: python -I hooks/replay_red_first.py <main-transcript.jsonl>...
Every thread (the main one and each subagent) is replayed in order. Prints one line per thread
with a source edit, `<session-8> <agent type> source=<n> blocks=<n>`, then totals per agent type.
Never prints paths or transcript text.
"""
import glob
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("red_first_guard", os.path.join(HERE, "red_first_guard.py"))
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def result_text(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text") or "" for b in content or [] if isinstance(b, dict))


def events(path, thread):
    """Hook-shaped events for one transcript file, in order."""
    commands = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            content = (line.get("message") or {}).get("content") if isinstance(line, dict) else None
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
                    if block.get("name") in guard.EDIT_TOOLS:
                        yield {"hook_event_name": "PreToolUse", "tool_name": block["name"],
                               "tool_input": tool_input, "cwd": line.get("cwd"), "agent_id": thread}
                    elif block.get("name") in guard.SHELL_TOOLS:
                        commands[block.get("id")] = (block["name"], tool_input)
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in commands:
                    name, tool_input = commands[block["tool_use_id"]]
                    text = result_text(block.get("content"))
                    event = {"tool_name": name, "tool_input": tool_input, "agent_id": thread}
                    if block.get("is_error"):
                        event.update(hook_event_name="PostToolUseFailure", error=text)
                    else:
                        event.update(hook_event_name="PostToolUse", tool_response={"stdout": text})
                    yield event


def replay(path, thread):
    """(source files first edited, blocks) for one transcript file. A resend is the same file."""
    state, source, blocks = None, 0, 0
    for event in events(path, thread):
        state, verdict = guard.decide(state, event)
        source += verdict in ("block", "pass-red")
        blocks += verdict == "block"
    return source, blocks


def agent_type(path):
    try:
        with open(path[:-len(".jsonl")] + ".meta.json", encoding="utf-8") as f:
            return str(json.load(f).get("agentType") or "unknown")
    except (OSError, ValueError):
        return "unknown"


def threads(main_path):
    yield "main", main_path
    pattern = os.path.join(main_path[:-len(".jsonl")], "subagents", "**", "agent-*.jsonl")
    for path in sorted(glob.glob(pattern, recursive=True)):
        yield agent_type(path), path


def main(argv):
    totals = {}
    for main_path in argv:
        session = os.path.basename(main_path)[:8]
        for kind, path in threads(main_path):
            source, blocks = replay(path, os.path.basename(path)[:-len(".jsonl")])
            total = totals.setdefault(kind, [0, 0, 0])
            total[0] += 1
            total[1] += source
            total[2] += blocks
            if source:
                print(f"{session} {kind} source={source} blocks={blocks}")
    for kind, (count, source, blocks) in sorted(totals.items()):
        print(f"total {kind} threads={count} source={source} blocks={blocks}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
