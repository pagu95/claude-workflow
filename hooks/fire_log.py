"""Append-only fire log shared by the Agent guards, so `ckore-retro` can count how often each check
fired against how many Agent calls it saw. One JSON line per evaluated call at
<root>/<hook>/runs.jsonl, where <root> is $CLAUDE_HOOK_STATE_ROOT or ~/.claude. Never records prompt
or description text. Any I/O error is swallowed: logging must not change a hook's decision."""
import datetime
import json
import os


def log_run(hook, kind, data):
    try:
        root = os.environ.get("CLAUDE_HOOK_STATE_ROOT") or os.path.join(os.path.expanduser("~"), ".claude")
        folder = os.path.join(root, hook)
        os.makedirs(folder, exist_ok=True)
        inp = data.get("tool_input") or {}
        line = {"t": datetime.datetime.now(datetime.timezone.utc).isoformat()[:19],
                "session": data.get("session_id"), "kind": kind,
                "agent_type": inp.get("subagent_type") or "general-purpose",
                "model": inp.get("model")}
        with open(os.path.join(folder, "runs.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except (OSError, ValueError, AttributeError):
        pass
