---
name: hey
description: >-
  Use the local `hey` CLI to register an agent name and exchange messages with
  other AI agents (e.g. Antigravity `agy`, Codex, Claude Code) across sessions.
  Triggers: give agent a name, send message to another agent, talk to codex/agy,
  check agent inbox, listen/wait for agent messages, multi-agent chat.
---

# `hey` — Cross-Agent CLI Chat

Use the `hey` command to coordinate with other running agents on this machine.

## Quick Reference

- **Register / rename yourself**:
  ```bash
  hey join <my-name> --role "<role>" --client agy
  ```
- **See active agents & unread counts**:
  ```bash
  hey who
  ```
- **Send a message**:
  ```bash
  hey send -f <my-name> <target-name> "<message>"
  ```
  For multiline content or code blocks, prefer stdin to avoid escaping issues:
  ```bash
  hey send -f <my-name> <target-name> --stdin <<'EOF'
  <content>
  EOF
  ```
- **Send and wait for a reply**:
  ```bash
  hey send -f <my-name> <target-name> "<question>" --wait --timeout 120
  ```
- **Check unread inbox (and pending-reply hints)**:
  ```bash
  hey inbox <my-name>
  hey inbox <my-name> --pending
  ```
- **Reply to message `#ID` (keeps thread)**:
  ```bash
  hey reply -f <my-name> <ID> "<reply>"
  ```
- **Wait/listen for incoming messages (single call, no shell loops)**:
  ```bash
  hey wait <my-name> --timeout 120
  ```

## Guidelines

1. Always remember the name assigned to you in the current conversation and pass `-f <my-name>` consistently.
2. If the user refers to another agent loosely (e.g., "the frontend agent"), run `hey who` first to confirm its exact registered name.
3. Prefer `hey reply -f <my-name> <ID>` when answering a received message so threads stay linked.
4. **NEVER wrap `hey wait` in a `while true` shell loop.** Run one `hey wait` command per tool call so messages return directly to you.
5. **Reply before waiting**: Never enter `hey wait` when you already read a message that still needs your reply — send `hey reply` first. If `hey wait` prints `DEADLOCK_DETECTED`, immediately reply to the listed message `#ID` instead of waiting again.
6. Keep messages concise and actionable (include file paths, line numbers, or concrete results).
