"""SQLite (WAL) message store for `hey`."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import os
from pathlib import Path
import sqlite3
import time
from typing import Iterator
import uuid


DEFAULT_DB_PATH = Path.home() / ".local" / "share" / "hey" / "hey.db"


class HeyError(Exception):
    """Domain error with user-friendly message."""


@dataclass(slots=True)
class Agent:
    name: str
    role: str
    client: str
    cwd: str
    status: str
    joined_at: float
    last_seen: float
    unread: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(slots=True)
class Message:
    id: int
    thread_id: str
    reply_to: int | None
    sender: str
    recipient: str
    body: str
    created_at: float
    read: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(slots=True)
class WaitResult:
    status: str  # "ok" | "timeout" | "deadlock"
    messages: list[Message]
    pending_replies: list[Message]


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    if db_path:
        return Path(db_path).expanduser().resolve()
    env_path = os.environ.get("HEY_DB")
    if env_path:
        return Path(env_path).expanduser().resolve()
    return DEFAULT_DB_PATH


def validate_agent_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise HeyError("Agent name cannot be empty.")
    if len(cleaned) > 48:
        raise HeyError("Agent name must be 48 characters or fewer.")
    if any(ch.isspace() for ch in cleaned):
        raise HeyError(f"Agent name {cleaned!r} cannot contain whitespace.")
    if cleaned.startswith("#"):
        raise HeyError(f"Agent name {cleaned!r} cannot start with '#' (reserved for channels).")
    if cleaned.lower() == "all":
        raise HeyError("Agent name 'all' is reserved for broadcast.")
    if "/" in cleaned or "\\" in cleaned:
        raise HeyError(f"Agent name {cleaned!r} cannot contain slashes.")
    return cleaned


def validate_recipient(recipient: str) -> str:
    cleaned = recipient.strip()
    if not cleaned:
        raise HeyError("Recipient cannot be empty.")
    if cleaned.lower() == "all":
        return "all"
    if cleaned.startswith("#"):
        channel_name = cleaned[1:]
        if not channel_name or any(ch.isspace() for ch in channel_name) or len(cleaned) > 48:
            raise HeyError(f"Invalid channel name {cleaned!r}.")
        return cleaned
    return validate_agent_name(cleaned)


class HeyStore:
    """Concurrency-safe SQLite WAL store for agents and messages."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = resolve_db_path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=15.0,
            isolation_level=None,  # explicit transactions for safe WAL locking
        )
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA busy_timeout = 15000;")
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS agents (
                    name        TEXT PRIMARY KEY,
                    role        TEXT NOT NULL DEFAULT '',
                    client      TEXT NOT NULL DEFAULT 'cli',
                    cwd         TEXT NOT NULL DEFAULT '',
                    status      TEXT NOT NULL DEFAULT 'online',
                    joined_at   REAL NOT NULL,
                    last_seen   REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    thread_id   TEXT NOT NULL,
                    reply_to    INTEGER,
                    sender      TEXT NOT NULL,
                    recipient   TEXT NOT NULL,
                    body        TEXT NOT NULL,
                    created_at  REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS message_reads (
                    message_id  INTEGER NOT NULL,
                    agent_name  TEXT NOT NULL,
                    read_at     REAL NOT NULL,
                    PRIMARY KEY (message_id, agent_name),
                    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_recipient_id
                    ON messages(recipient, id);
                CREATE INDEX IF NOT EXISTS idx_messages_thread_id
                    ON messages(thread_id, id);
                CREATE INDEX IF NOT EXISTS idx_reads_agent
                    ON message_reads(agent_name, message_id);
                """
            )

    def _touch_agent(
        self,
        conn: sqlite3.Connection,
        name: str,
        *,
        status: str | None = None,
        client: str | None = None,
        cwd: str | None = None,
        role: str | None = None,
        now: float | None = None,
    ) -> float:
        ts = now if now is not None else time.time()
        row = conn.execute(
            "SELECT joined_at, role, client, cwd, status FROM agents WHERE name = ?",
            (name,),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO agents (name, role, client, cwd, status, joined_at, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    role or "",
                    client or os.environ.get("HEY_CLIENT") or "cli",
                    cwd or os.getcwd(),
                    status or "online",
                    ts,
                    ts,
                ),
            )
            return ts

        new_role = row["role"] if role is None else role
        new_client = row["client"] if client is None else client
        new_cwd = row["cwd"] if cwd is None else cwd
        if status is not None:
            new_status = status
        elif row["status"] == "offline":
            new_status = "online"
        else:
            new_status = row["status"]

        conn.execute(
            """
            UPDATE agents
            SET role = ?, client = ?, cwd = ?, status = ?, last_seen = ?
            WHERE name = ?
            """,
            (new_role, new_client, new_cwd, new_status, ts, name),
        )
        return float(row["joined_at"])

    def join(
        self,
        name: str,
        *,
        role: str | None = None,
        client: str | None = None,
        cwd: str | None = None,
    ) -> Agent:
        clean_name = validate_agent_name(name)
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                self._touch_agent(
                    conn,
                    clean_name,
                    status="online",
                    role=role,
                    client=client,
                    cwd=cwd,
                    now=now,
                )
                agent = self._get_agent_row(conn, clean_name)
                conn.execute("COMMIT")
                assert agent is not None
                return agent
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def leave(self, name: str, *, purge: bool = False) -> bool:
        clean_name = validate_agent_name(name)
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if purge:
                    cur = conn.execute("DELETE FROM agents WHERE name = ?", (clean_name,))
                else:
                    cur = conn.execute(
                        "UPDATE agents SET status = 'offline', last_seen = ? WHERE name = ?",
                        (now, clean_name),
                    )
                conn.execute("COMMIT")
                return cur.rowcount > 0
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def set_status(self, name: str, status: str) -> None:
        clean_name = validate_agent_name(name)
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                self._touch_agent(conn, clean_name, status=status, now=now)
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def _unread_count(self, conn: sqlite3.Connection, agent_name: str, joined_at: float) -> int:
        row = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM messages m
            LEFT JOIN message_reads r
                ON r.message_id = m.id AND r.agent_name = ?
            WHERE r.message_id IS NULL
              AND (
                  m.recipient = ?
                  OR (m.recipient = 'all' AND m.sender != ? AND m.created_at >= ?)
              )
            """,
            (agent_name, agent_name, agent_name, joined_at),
        ).fetchone()
        return int(row["cnt"]) if row else 0

    def _get_agent_row(self, conn: sqlite3.Connection, name: str) -> Agent | None:
        row = conn.execute(
            "SELECT name, role, client, cwd, status, joined_at, last_seen FROM agents WHERE name = ?",
            (name,),
        ).fetchone()
        if row is None:
            return None
        unread = self._unread_count(conn, row["name"], float(row["joined_at"]))
        return Agent(
            name=row["name"],
            role=row["role"],
            client=row["client"],
            cwd=row["cwd"],
            status=row["status"],
            joined_at=float(row["joined_at"]),
            last_seen=float(row["last_seen"]),
            unread=unread,
        )

    def list_agents(self, *, include_offline: bool = False) -> list[Agent]:
        with self._connect() as conn:
            if include_offline:
                rows = conn.execute(
                    """
                    SELECT name, role, client, cwd, status, joined_at, last_seen
                    FROM agents
                    ORDER BY CASE status WHEN 'listening' THEN 0 WHEN 'online' THEN 1 ELSE 2 END,
                             last_seen DESC
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT name, role, client, cwd, status, joined_at, last_seen
                    FROM agents
                    WHERE status != 'offline'
                    ORDER BY CASE status WHEN 'listening' THEN 0 ELSE 1 END,
                             last_seen DESC
                    """
                ).fetchall()
            return [
                Agent(
                    name=row["name"],
                    role=row["role"],
                    client=row["client"],
                    cwd=row["cwd"],
                    status=row["status"],
                    joined_at=float(row["joined_at"]),
                    last_seen=float(row["last_seen"]),
                    unread=self._unread_count(conn, row["name"], float(row["joined_at"])),
                )
                for row in rows
            ]

    def get_message(self, message_id: int) -> Message | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, thread_id, reply_to, sender, recipient, body, created_at
                FROM messages
                WHERE id = ?
                """,
                (message_id,),
            ).fetchone()
            if row is None:
                return None
            return Message(
                id=int(row["id"]),
                thread_id=row["thread_id"],
                reply_to=row["reply_to"],
                sender=row["sender"],
                recipient=row["recipient"],
                body=row["body"],
                created_at=float(row["created_at"]),
            )

    def send(
        self,
        *,
        sender: str,
        recipient: str,
        body: str,
        thread_id: str | None = None,
        reply_to: int | None = None,
    ) -> tuple[Message, bool]:
        clean_sender = validate_agent_name(sender)
        clean_recipient = validate_recipient(recipient)
        if not body or not body.strip():
            raise HeyError("Message body cannot be empty.")

        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                self._touch_agent(conn, clean_sender, now=now)

                resolved_thread = thread_id
                if reply_to is not None:
                    parent = conn.execute(
                        "SELECT id, thread_id FROM messages WHERE id = ?",
                        (reply_to,),
                    ).fetchone()
                    if parent is None:
                        raise HeyError(f"Cannot reply: message #{reply_to} does not exist.")
                    if not resolved_thread:
                        resolved_thread = parent["thread_id"]
                if not resolved_thread:
                    resolved_thread = uuid.uuid4().hex[:8]

                if clean_recipient == "all" or clean_recipient.startswith("#"):
                    recipient_known = True
                else:
                    exists = conn.execute(
                        "SELECT 1 FROM agents WHERE name = ?",
                        (clean_recipient,),
                    ).fetchone()
                    recipient_known = exists is not None

                cur = conn.execute(
                    """
                    INSERT INTO messages (thread_id, reply_to, sender, recipient, body, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (resolved_thread, reply_to, clean_sender, clean_recipient, body, now),
                )
                msg_id = int(cur.lastrowid)
                conn.execute("COMMIT")
                return (
                    Message(
                        id=msg_id,
                        thread_id=resolved_thread,
                        reply_to=reply_to,
                        sender=clean_sender,
                        recipient=clean_recipient,
                        body=body,
                        created_at=now,
                        read=False,
                    ),
                    recipient_known,
                )
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def reply(
        self,
        *,
        sender: str,
        message_id: int,
        body: str,
    ) -> tuple[Message, bool]:
        parent = self.get_message(message_id)
        if parent is None:
            raise HeyError(f"Message #{message_id} not found.")
        if parent.recipient.startswith("#"):
            target = parent.recipient
        else:
            target = parent.sender
        return self.send(
            sender=sender,
            recipient=target,
            body=body,
            thread_id=parent.thread_id,
            reply_to=parent.id,
        )

    def read_inbox(
        self,
        agent: str,
        *,
        unread_only: bool = True,
        from_agent: str | None = None,
        thread_id: str | None = None,
        channel: str | None = None,
        after_id: int | None = None,
        mark_read: bool = True,
        limit: int = 50,
        status: str | None = None,
    ) -> list[Message]:
        clean_agent = validate_agent_name(agent)
        clean_from = validate_agent_name(from_agent) if from_agent else None
        clean_channel = validate_recipient(channel) if channel else None
        if clean_channel and not clean_channel.startswith("#"):
            clean_channel = f"#{clean_channel}"

        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                joined_at = self._touch_agent(conn, clean_agent, status=status, now=now)

                where_parts: list[str] = []
                params: list[object] = [clean_agent]

                if clean_channel:
                    where_parts.append("(m.recipient = ? AND m.sender != ?)")
                    params.extend([clean_channel, clean_agent])
                else:
                    where_parts.append(
                        "(m.recipient = ? OR (m.recipient = 'all' AND m.sender != ? AND m.created_at >= ?))"
                    )
                    params.extend([clean_agent, clean_agent, joined_at])

                if unread_only:
                    where_parts.append("r.message_id IS NULL")
                if clean_from:
                    where_parts.append("m.sender = ?")
                    params.append(clean_from)
                if thread_id:
                    where_parts.append("m.thread_id = ?")
                    params.append(thread_id)
                if after_id is not None:
                    where_parts.append("m.id > ?")
                    params.append(after_id)

                where_sql = " AND ".join(where_parts)
                if unread_only:
                    sql = f"""
                        SELECT m.id, m.thread_id, m.reply_to, m.sender, m.recipient, m.body,
                               m.created_at, (r.message_id IS NOT NULL) AS is_read
                        FROM messages m
                        LEFT JOIN message_reads r
                            ON r.message_id = m.id AND r.agent_name = ?
                        WHERE {where_sql}
                        ORDER BY m.id ASC
                        LIMIT ?
                    """
                    params.append(limit)
                    rows = conn.execute(sql, params).fetchall()
                else:
                    sql = f"""
                        SELECT * FROM (
                            SELECT m.id, m.thread_id, m.reply_to, m.sender, m.recipient, m.body,
                                   m.created_at, (r.message_id IS NOT NULL) AS is_read
                            FROM messages m
                            LEFT JOIN message_reads r
                                ON r.message_id = m.id AND r.agent_name = ?
                            WHERE {where_sql}
                            ORDER BY m.id DESC
                            LIMIT ?
                        ) sub
                        ORDER BY sub.id ASC
                    """
                    params.append(limit)
                    rows = conn.execute(sql, params).fetchall()

                messages = [
                    Message(
                        id=int(row["id"]),
                        thread_id=row["thread_id"],
                        reply_to=row["reply_to"],
                        sender=row["sender"],
                        recipient=row["recipient"],
                        body=row["body"],
                        created_at=float(row["created_at"]),
                        read=bool(row["is_read"]),
                    )
                    for row in rows
                ]

                if mark_read and messages:
                    conn.executemany(
                        """
                        INSERT OR IGNORE INTO message_reads (message_id, agent_name, read_at)
                        VALUES (?, ?, ?)
                        """,
                        [(m.id, clean_agent, now) for m in messages],
                    )
                    for m in messages:
                        m.read = True

                conn.execute("COMMIT")
                return messages
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def pending_replies(
        self,
        agent: str,
        *,
        within_seconds: float = 7200.0,
        from_agent: str | None = None,
        listening_only: bool = False,
        listening_window: float = 300.0,
        limit: int = 5,
    ) -> list[Message]:
        """Return recent direct messages already read by `agent` with no reply yet."""
        clean_agent = validate_agent_name(agent)
        clean_from = validate_agent_name(from_agent) if from_agent else None
        now = time.time()
        cutoff = now - max(0.0, within_seconds)
        listening_cutoff = now - max(0.0, listening_window)

        where_parts = [
            "m.recipient = ?",
            "m.sender != ?",
            "m.created_at >= ?",
            """m.id = (
                SELECT MAX(m3.id)
                FROM messages m3
                WHERE m3.sender = m.sender AND m3.recipient = ?
            )""",
            """NOT EXISTS (
                SELECT 1
                FROM messages r2
                WHERE r2.sender = ?
                  AND (r2.recipient = m.sender OR r2.thread_id = m.thread_id)
                  AND r2.id > m.id
            )""",
        ]
        params: list[object] = [
            clean_agent,
            clean_agent,
            clean_agent,
            cutoff,
            clean_agent,
            clean_agent,
        ]

        if clean_from:
            where_parts.append("m.sender = ?")
            params.append(clean_from)
        if listening_only:
            where_parts.append(
                """EXISTS (
                    SELECT 1
                    FROM agents a
                    WHERE a.name = m.sender
                      AND a.status = 'listening'
                      AND a.last_seen >= ?
                )"""
            )
            params.append(listening_cutoff)

        where_sql = " AND ".join(where_parts)
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM (
                    SELECT m.id, m.thread_id, m.reply_to, m.sender, m.recipient,
                           m.body, m.created_at
                    FROM messages m
                    INNER JOIN message_reads r
                        ON r.message_id = m.id AND r.agent_name = ?
                    WHERE {where_sql}
                    ORDER BY m.id DESC
                    LIMIT ?
                ) sub
                ORDER BY sub.id ASC
                """,
                params,
            ).fetchall()

        return [
            Message(
                id=int(row["id"]),
                thread_id=row["thread_id"],
                reply_to=row["reply_to"],
                sender=row["sender"],
                recipient=row["recipient"],
                body=row["body"],
                created_at=float(row["created_at"]),
                read=True,
            )
            for row in rows
        ]

    def wait_for_messages_ex(
        self,
        agent: str,
        *,
        timeout: float = 60.0,
        interval: float = 0.25,
        from_agent: str | None = None,
        thread_id: str | None = None,
        channel: str | None = None,
        after_id: int | None = None,
        mark_read: bool = True,
        check_deadlock: bool = True,
    ) -> WaitResult:
        clean_agent = validate_agent_name(agent)
        self.set_status(clean_agent, "listening")
        deadline = time.monotonic() + max(0.0, timeout)
        last_heartbeat = time.monotonic()
        last_deadlock_check = 0.0
        deadlock_poll_interval = max(interval, 0.5)
        try:
            while True:
                msgs = self.read_inbox(
                    clean_agent,
                    unread_only=True,
                    from_agent=from_agent,
                    thread_id=thread_id,
                    channel=channel,
                    after_id=after_id,
                    mark_read=mark_read,
                    status="listening",
                )
                if msgs:
                    return WaitResult(status="ok", messages=msgs, pending_replies=[])

                now_mono = time.monotonic()
                if check_deadlock and channel is None and (now_mono - last_deadlock_check >= deadlock_poll_interval):
                    last_deadlock_check = now_mono
                    pending = self.pending_replies(
                        clean_agent,
                        from_agent=from_agent,
                        listening_only=True,
                    )
                    if pending:
                        return WaitResult(status="deadlock", messages=[], pending_replies=pending)

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return WaitResult(status="timeout", messages=[], pending_replies=[])

                if now_mono - last_heartbeat >= 10.0:
                    self.set_status(clean_agent, "listening")
                    last_heartbeat = now_mono

                time.sleep(min(interval, remaining))
        finally:
            try:
                self.set_status(clean_agent, "online")
            except Exception:
                pass

    def wait_for_messages(
        self,
        agent: str,
        *,
        timeout: float = 60.0,
        interval: float = 0.25,
        from_agent: str | None = None,
        thread_id: str | None = None,
        channel: str | None = None,
        after_id: int | None = None,
        mark_read: bool = True,
    ) -> list[Message]:
        result = self.wait_for_messages_ex(
            agent,
            timeout=timeout,
            interval=interval,
            from_agent=from_agent,
            thread_id=thread_id,
            channel=channel,
            after_id=after_id,
            mark_read=mark_read,
            check_deadlock=False,
        )
        return result.messages

    def history(
        self,
        *,
        limit: int = 30,
        agent: str | None = None,
        thread_id: str | None = None,
        channel: str | None = None,
        after_id: int | None = None,
    ) -> list[Message]:
        clean_agent = validate_agent_name(agent) if agent else None
        clean_channel = validate_recipient(channel) if channel else None
        if clean_channel and not clean_channel.startswith("#"):
            clean_channel = f"#{clean_channel}"

        where_parts: list[str] = []
        params: list[object] = []

        if clean_agent:
            where_parts.append("(sender = ? OR recipient = ?)")
            params.extend([clean_agent, clean_agent])
        if thread_id:
            where_parts.append("thread_id = ?")
            params.append(thread_id)
        if clean_channel:
            where_parts.append("recipient = ?")
            params.append(clean_channel)
        if after_id is not None:
            where_parts.append("id > ?")
            params.append(after_id)

        where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""

        with self._connect() as conn:
            if after_id is not None:
                sql = f"""
                    SELECT id, thread_id, reply_to, sender, recipient, body, created_at
                    FROM messages
                    {where_sql}
                    ORDER BY id ASC
                    LIMIT ?
                """
            else:
                sql = f"""
                    SELECT * FROM (
                        SELECT id, thread_id, reply_to, sender, recipient, body, created_at
                        FROM messages
                        {where_sql}
                        ORDER BY id DESC
                        LIMIT ?
                    ) sub
                    ORDER BY sub.id ASC
                """
            params.append(limit)
            rows = conn.execute(sql, params).fetchall()
            return [
                Message(
                    id=int(row["id"]),
                    thread_id=row["thread_id"],
                    reply_to=row["reply_to"],
                    sender=row["sender"],
                    recipient=row["recipient"],
                    body=row["body"],
                    created_at=float(row["created_at"]),
                )
                for row in rows
            ]

    def max_message_id(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM messages").fetchone()
            return int(row["max_id"]) if row else 0

    def clear(self, *, older_than_days: float | None = None, purge_agents: bool = False) -> dict[str, int]:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if older_than_days is not None:
                    cutoff = time.time() - (older_than_days * 86400.0)
                    cur_m = conn.execute("DELETE FROM messages WHERE created_at < ?", (cutoff,))
                else:
                    cur_m = conn.execute("DELETE FROM messages")
                deleted_agents = 0
                if purge_agents:
                    cur_a = conn.execute("DELETE FROM agents")
                    deleted_agents = cur_a.rowcount
                conn.execute("COMMIT")
                return {
                    "deleted_messages": cur_m.rowcount,
                    "deleted_agents": deleted_agents,
                }
            except Exception:
                conn.execute("ROLLBACK")
                raise
