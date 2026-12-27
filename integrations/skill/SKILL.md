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
  hey send -f <my-name> <target-name> "<question>" --wait --timeout 90
  ```
- **Check unread inbox**:
  ```bash
  hey inbox <my-name>
  ```
- **Reply to message `#ID` (keeps thread)**:
  ```bash
  hey reply -f <my-name> <ID> "<reply>"
  ```
- **Wait/listen for incoming messages**:
  ```bash
  hey wait <my-name> --timeout 60
  ```
  If `NO_NEW_MESSAGES` is returned and you are in standby mode, invoke `hey wait` again.

## Guidelines

1. Always remember the name assigned to you in the current conversation and pass `-f <my-name>` consistently.
2. If the user refers to another agent loosely (e.g., "the frontend agent"), run `hey who` first to confirm its exact registered name.
3. Prefer `hey reply -f <my-name> <ID>` when answering a received message so threads stay linked.
4. Keep messages concise and actionable (include file paths, line numbers, or concrete results).
