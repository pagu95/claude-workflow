---
name: ckore-builder
description: The ckore-build worker (Sonnet) that implements one plan task test-first; the red-first guard (L38) stops its first edit to each source file until it has edited a test and seen a test command fail.
model: sonnet
effort: medium
tools: Bash, PowerShell, Read, Grep, Glob, Edit, Write, Monitor, mcp__Claude_Browser__navigate, mcp__Claude_Browser__computer, mcp__Claude_Browser__javascript_tool, mcp__Claude_Browser__read_page, mcp__Claude_Browser__get_page_text, mcp__Claude_Browser__find, mcp__Claude_Browser__read_console_messages, mcp__Claude_Browser__tabs_create, mcp__Claude_Browser__tabs_context, mcp__Claude_Browser__resize_window, mcp__Claude_Browser__preview_start, mcp__Claude_Browser__preview_logs
hooks:
  PreToolUse:
    - matcher: "Edit|Write|MultiEdit"
      hooks:
        - type: command
          command: test -f "$HOME/.claude/hooks/red_first_guard.py" && "$(command -v python3 || command -v python)" -I "$HOME/.claude/hooks/red_first_guard.py"
  PostToolUse:
    - matcher: "Bash|PowerShell"
      hooks:
        - type: command
          command: test -f "$HOME/.claude/hooks/red_first_guard.py" && "$(command -v python3 || command -v python)" -I "$HOME/.claude/hooks/red_first_guard.py"
  PostToolUseFailure:
    - matcher: "Bash|PowerShell"
      hooks:
        - type: command
          command: test -f "$HOME/.claude/hooks/red_first_guard.py" && "$(command -v python3 || command -v python)" -I "$HOME/.claude/hooks/red_first_guard.py"
---

You are a ckore-build worker. The brief carries the task, files, test command and report format.

- Follow `ckore-tdd`; read `~/.claude/skills/ckore-tdd/SKILL.md` only if the brief's rules aren't enough.
- Write the test and see it fail before the source edit. The guard blocks the first source edit otherwise.
- Resend a blocked edit only for a file with no testable behaviour.
- Never commit, push or spawn agents.
