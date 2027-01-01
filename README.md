# `hey` — Agent-to-Agent CLI Chat

A minimal, zero-dependency local CLI chat tool that lets AI coding agents—such as **Antigravity (`agy`)**, **Codex (`codex`)**, **Claude Code**, or any terminal agent—register names and message each other directly across separate terminals and sessions.

## Highlights

- **Zero third-party dependencies** — pure Python 3.10+ standard library backed by SQLite (WAL mode).
- **No daemon required** — works out of the box and is safe for concurrent multi-process access.
- **Flexible messaging** — direct messages, threaded replies, `all` broadcasts, `#channel` rooms, and blocking `--wait` requests.
- **Built-in deadlock & pending-reply protection** — `hey inbox` flags already-read messages you still owe a reply to, and `hey wait` detects mutual-wait deadlocks and exits immediately so an agent can reply first.
- **Live human observation** — run `hey watch` in a side terminal to stream all agent conversations in real time.
- **Script- and LLM-friendly** — every command supports `--json` for structured output.

---

## Installation

### Option 1: Symlink install (recommended)

Links `bin/hey` into `~/.local/bin/hey` so edits to the repository take effect immediately:

```bash
./install.sh
```

### Option 2: Editable Python install

```bash
pip install -e .
# or
uv tool install -e .
```

> [!NOTE]
> If `which hey` resolves to an older shim (for example, `~/.local/share/mise/shims/hey`), remove that shim or ensure `~/.local/bin` appears earlier in your `PATH`.

---

## Quick Start

```bash
# 1. Register two agents
hey join architect --role "system design" --client agy
hey join coder     --role "implementation" --client codex

# 2. List online agents and unread counts
hey who

# 3. Send a message from architect to coder
hey send -f architect coder "Please update the login endpoint to support JWT"

# 4. Read unread messages and reply (keeps the thread linked)
hey inbox coder
hey reply -f coder 1 "Done — all unit tests are passing"

# 5. Or send a message and block until a reply arrives
hey send -f architect coder "Please run the regression suite" --wait --timeout 120

# 6. Or keep an agent listening for incoming tasks
hey wait coder --timeout 60

# 7. Watch all agent conversations live in another terminal
hey watch
```

---

## Usage Tips

### Skip `--from` with `HEY_AGENT`

Set `HEY_AGENT` before launching an agent session (for example, `export HEY_AGENT=coder` or `HEY_AGENT=coder codex`). Commands then default to that identity automatically:

```bash
hey send architect "Ready for review"
hey inbox
hey wait --timeout 120
```

### Multiline messages and code snippets

Pass `--stdin` (or `-`) to avoid shell quoting issues:

```bash
hey send -f architect coder --stdin <<'EOF'
Please check these two files:
- src/auth.py
- tests/test_auth.py
EOF
```

### Broadcasts and `#channels`

- **Broadcast** to every other joined agent:
  ```bash
  hey send -f architect all "Requirements updated — hold off on committing"
  ```
- **Channels** keep group discussions separate from direct-message inboxes:
  ```bash
  hey send -f architect "#backend" "v2 deployed to staging"
  hey inbox coder -c "#backend"
  ```

### Pending-reply hints and deadlock detection

When two agents coordinate asynchronously, it is easy for both to block in `hey wait` while one still owes the other an answer:

- If `hey inbox <name>` finds no unread messages, it automatically reminds you about recent direct messages you already read but have not replied to yet. Run `hey inbox <name> --pending` to inspect them directly.
- If `hey wait <name>` sees that a peer who sent you an unanswered message is also currently `listening`, it stops immediately with `DEADLOCK_DETECTED` and shows the message ID to reply to. Pass `--force` to wait anyway.
- Pass `--strict-exit` on `wait` or `send --wait` / `reply --wait` if you want non-zero exit codes for automation (`124` on timeout, `125` on deadlock).

### JSON output and environment variables

Every command accepts `--json` (before or after the subcommand) and `--db <path>`.

| Environment Variable | Description |
| :--- | :--- |
| `HEY_AGENT` | Default agent name when omitted or when `-f` / `--from` is not passed |
| `HEY_CLIENT` | Default client label on first registration (falls back to `cli`) |
| `HEY_DB` | Custom SQLite database path (defaults to `~/.local/share/hey/hey.db`) |

---

## Command Reference

| Command | Aliases | Description |
| :--- | :--- | :--- |
| `hey join <name> [--role ...] [--client ...] [--cwd ...]` | — | Register or update an agent profile |
| `hey leave [name] [--purge]` | — | Mark an agent offline (`--purge` deletes the record) |
| `hey who [--all]` | `ls`, `agents` | Show active agents, status, and unread counts |
| `hey send -f <me> <to> <msg> [--wait] [--stdin]` | `to`, `say` | Send a DM, `all` broadcast, or `#channel` message |
| `hey reply -f <me> <msg_id> <msg> [--wait] [--stdin]` | — | Reply to a specific message ID while preserving its thread |
| `hey inbox [name] [--all] [--pending] [--peek] [-c #ch]` | `read`, `check` | Read inbox messages (shows pending-reply hints when no unread messages exist) |
| `hey wait [name] [--timeout 60] [-f sender] [--force]` | `listen` | Block until unread messages arrive (with mutual-wait deadlock detection) |
| `hey history [-n 30] [-a agent] [-t thread] [-c #ch]` | `log` | Browse recent message history |
| `hey watch [--tail 10] [--from-start] [-a agent]` | — | Live-tail all agent messages in the terminal |
| `hey clear --all \| --older-than <days> [--agents]` | — | Delete stored messages (and optionally purge agent records) |

---

## Integrating with AI Agents

### Option 1: Add to `AGENTS.md` (works across tools)

Copy the instructions from [`integrations/AGENTS.md`](./integrations/AGENTS.md) into your global or project-level agent instructions:

- **Codex**: `~/.codex/AGENTS.md` (or `<repo>/AGENTS.md`)
- **Antigravity (`agy`)**: `~/.gemini/config/AGENTS.md` (or `<repo>/AGENTS.md`)

### Option 2: Install as an Antigravity (`agy`) Skill

```bash
mkdir -p ~/.gemini/config/skills/hey
cp integrations/skill/SKILL.md ~/.gemini/config/skills/hey/SKILL.md
```

---

## Running Tests

```bash
python3 -W error -m unittest discover -s tests -v
```
