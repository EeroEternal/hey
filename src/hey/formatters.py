"""Human- and LLM-friendly output formatting for `hey`."""

from __future__ import annotations

from datetime import datetime
import json
import time

from .store import Agent, Message


def format_timestamp(ts: float, *, include_date: bool = False) -> str:
    dt = datetime.fromtimestamp(ts)
    return dt.strftime("%Y-%m-%d %H:%M:%S" if include_date else "%H:%M:%S")


def format_relative(ts: float, now: float | None = None) -> str:
    cur = now if now is not None else time.time()
    diff = max(0, int(cur - ts))
    if diff < 5:
        return "just now"
    if diff < 60:
        return f"{diff}s ago"
    if diff < 3600:
        return f"{diff // 60}m ago"
    if diff < 86400:
        return f"{diff // 3600}h ago"
    return f"{diff // 86400}d ago"


def format_json(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def format_agents(agents: list[Agent]) -> str:
    if not agents:
        return "No active agents. Use `hey join <name>` to register one."

    now = time.time()
    headers = ["NAME", "STATUS", "CLIENT", "UNREAD", "SEEN", "ROLE", "CWD"]
    rows = []
    for a in agents:
        rows.append(
            [
                a.name,
                a.status,
                a.client,
                str(a.unread),
                format_relative(a.last_seen, now),
                a.role or "-",
                a.cwd or "-",
            ]
        )

    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            if i < 5:  # align fixed columns cleanly
                widths[i] = max(widths[i], len(cell))

    lines = [
        "  ".join(h.ljust(widths[i]) if i < 5 else h for i, h in enumerate(headers))
    ]
    for row in rows:
        lines.append(
            "  ".join(cell.ljust(widths[i]) if i < 5 else cell for i, cell in enumerate(row))
        )
    return "\n".join(lines)


def format_message_block(msg: Message, *, include_date: bool = False) -> str:
    ts = format_timestamp(msg.created_at, include_date=include_date)
    reply_part = f" reply:#{msg.reply_to}" if msg.reply_to is not None else ""
    header = f"[#{msg.id} | {ts} | thread:{msg.thread_id}{reply_part}] {msg.sender} -> {msg.recipient}"
    if "\n" in msg.body:
        indented = "\n".join(f"  {line}" for line in msg.body.splitlines())
        return f"{header}\n{indented}"
    return f"{header}: {msg.body}"


def format_messages(messages: list[Message], *, include_date: bool = False) -> str:
    return "\n".join(format_message_block(m, include_date=include_date) for m in messages)
