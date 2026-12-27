"""Command-line interface for `hey`."""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time

from . import __version__
from .formatters import (
    format_agents,
    format_json,
    format_message_block,
    format_messages,
)
from .store import HeyError, HeyStore, Message


def _resolve_agent(explicit: str | None, *, purpose: str = "agent") -> str:
    name = explicit or os.environ.get("HEY_AGENT")
    if not name or not name.strip():
        raise HeyError(
            f"Missing {purpose} name. Pass it explicitly (e.g. --from <name>) or set HEY_AGENT."
        )
    return name.strip()


def _resolve_body(parts: list[str], *, use_stdin: bool) -> str:
    if use_stdin or parts == ["-"]:
        data = sys.stdin.read()
        return data.rstrip("\n")
    if not parts:
        if not sys.stdin.isatty():
            return sys.stdin.read().rstrip("\n")
        raise HeyError("Message text is required (or pass --stdin / '-' to read from stdin).")
    return " ".join(parts)


def _cmd_join(store: HeyStore, args: argparse.Namespace) -> int:
    agent = store.join(
        args.name,
        role=args.role,
        client=args.client,
        cwd=args.cwd,
    )
    if args.json:
        print(format_json({"status": "ok", "agent": agent.to_dict()}))
    else:
        role_note = f" ({agent.role})" if agent.role else ""
        unread_note = f" | {agent.unread} unread message(s)" if agent.unread else ""
        print(f"Joined as '{agent.name}'{role_note} [{agent.client}]{unread_note}")
    return 0


def _cmd_leave(store: HeyStore, args: argparse.Namespace) -> int:
    name = _resolve_agent(args.name, purpose="agent")
    removed = store.leave(name, purge=args.purge)
    if args.json:
        print(format_json({"status": "ok", "agent": name, "changed": removed, "purged": args.purge}))
    else:
        if removed:
            action = "Removed" if args.purge else "Marked offline"
            print(f"{action}: '{name}'")
        else:
            print(f"Agent '{name}' was not registered.")
    return 0


def _cmd_who(store: HeyStore, args: argparse.Namespace) -> int:
    agents = store.list_agents(include_offline=args.all)
    if args.json:
        print(format_json({"status": "ok", "agents": [a.to_dict() for a in agents]}))
    else:
        print(format_agents(agents))
    return 0


def _wait_after_send(
    store: HeyStore,
    *,
    sender: str,
    sent: Message,
    timeout: float,
    interval: float,
    as_json: bool,
    recipient_known: bool,
    strict_exit: bool,
) -> int:
    is_broadcast_or_channel = sent.recipient == "all" or sent.recipient.startswith("#")
    wait_from = None if is_broadcast_or_channel else sent.recipient
    wait_channel = sent.recipient if sent.recipient.startswith("#") else None
    replies = store.wait_for_messages(
        sender,
        timeout=timeout,
        interval=interval,
        from_agent=wait_from,
        thread_id=sent.thread_id if is_broadcast_or_channel else None,
        channel=wait_channel,
        after_id=sent.id,
        mark_read=True,
    )
    if as_json:
        print(
            format_json(
                {
                    "status": "ok" if replies else "timeout",
                    "sent": sent.to_dict(),
                    "recipient_registered": recipient_known,
                    "replies": [m.to_dict() for m in replies],
                }
            )
        )
    else:
        print(f"Sent #{sent.id} to {sent.recipient} (thread:{sent.thread_id})")
        if not recipient_known:
            print(f"Note: '{sent.recipient}' has not joined yet; message queued in inbox.")
        if replies:
            print("--- Reply received ---")
            print(format_messages(replies))
        else:
            print(f"NO_REPLY (timeout after {timeout:g}s on thread:{sent.thread_id})")
    if not replies and strict_exit:
        return 124
    return 0


def _cmd_send(store: HeyStore, args: argparse.Namespace) -> int:
    sender = _resolve_agent(args.sender, purpose="sender")
    body = _resolve_body(args.message, use_stdin=args.stdin)
    sent, known = store.send(
        sender=sender,
        recipient=args.to,
        body=body,
        thread_id=args.thread,
        reply_to=args.reply_to,
    )
    if args.wait:
        return _wait_after_send(
            store,
            sender=sender,
            sent=sent,
            timeout=args.timeout,
            interval=args.interval,
            as_json=args.json,
            recipient_known=known,
            strict_exit=args.strict_exit,
        )

    if args.json:
        print(
            format_json(
                {
                    "status": "ok",
                    "message": sent.to_dict(),
                    "recipient_registered": known,
                }
            )
        )
    else:
        print(f"Sent #{sent.id} ({sent.sender} -> {sent.recipient}, thread:{sent.thread_id})")
        if not known:
            print(f"Note: '{sent.recipient}' has not joined yet; message queued in inbox.")
    return 0


def _cmd_reply(store: HeyStore, args: argparse.Namespace) -> int:
    sender = _resolve_agent(args.sender, purpose="sender")
    body = _resolve_body(args.message, use_stdin=args.stdin)
    sent, known = store.reply(sender=sender, message_id=args.message_id, body=body)
    if args.wait:
        return _wait_after_send(
            store,
            sender=sender,
            sent=sent,
            timeout=args.timeout,
            interval=args.interval,
            as_json=args.json,
            recipient_known=known,
            strict_exit=args.strict_exit,
        )

    if args.json:
        print(
            format_json(
                {
                    "status": "ok",
                    "message": sent.to_dict(),
                    "recipient_registered": known,
                }
            )
        )
    else:
        print(
            f"Replied #{sent.id} to #{args.message_id} "
            f"({sent.sender} -> {sent.recipient}, thread:{sent.thread_id})"
        )
    return 0


def _cmd_inbox(store: HeyStore, args: argparse.Namespace) -> int:
    name = _resolve_agent(args.name, purpose="agent")
    if args.pending:
        pending = store.pending_replies(name, from_agent=args.sender, limit=args.limit)
        if args.json:
            print(
                format_json(
                    {
                        "status": "ok",
                        "agent": name,
                        "pending_replies": [m.to_dict() for m in pending],
                    }
                )
            )
        else:
            if not pending:
                print(f"No pending replies for '{name}'.")
            else:
                print(f"Read message(s) awaiting reply from '{name}':")
                print(format_messages(pending))
                last_id = pending[-1].id
                print(f"Tip: reply with `hey reply -f {name} {last_id} \"<message>\"`")
        return 0

    messages = store.read_inbox(
        name,
        unread_only=not args.all,
        from_agent=args.sender,
        thread_id=args.thread,
        channel=args.channel,
        mark_read=not args.peek,
        limit=args.limit,
    )
    pending: list[Message] = []
    if not messages and not args.all and not args.channel:
        pending = store.pending_replies(name, from_agent=args.sender, limit=3)

    if args.json:
        payload: dict[str, object] = {
            "status": "ok",
            "agent": name,
            "messages": [m.to_dict() for m in messages],
        }
        if not args.all and not args.channel:
            payload["pending_replies"] = [m.to_dict() for m in pending]
        print(format_json(payload))
    else:
        if not messages:
            label = "messages" if args.all else "unread messages"
            print(f"No {label} for '{name}'.")
            if pending:
                print("Unanswered message(s) you already read (reply if still pending):")
                print(format_messages(pending))
                last_id = pending[-1].id
                print(f"Tip: reply with `hey reply -f {name} {last_id} \"<message>\"`")
        else:
            print(format_messages(messages))
    return 0


def _cmd_wait(store: HeyStore, args: argparse.Namespace) -> int:
    name = _resolve_agent(args.name, purpose="agent")
    result = store.wait_for_messages_ex(
        name,
        timeout=args.timeout,
        interval=args.interval,
        from_agent=args.sender,
        thread_id=args.thread,
        channel=args.channel,
        mark_read=not args.peek,
        check_deadlock=not args.force,
    )
    if args.json:
        payload: dict[str, object] = {
            "status": result.status,
            "agent": name,
            "messages": [m.to_dict() for m in result.messages],
        }
        if result.pending_replies:
            payload["pending_replies"] = [m.to_dict() for m in result.pending_replies]
        print(format_json(payload))
    else:
        if result.status == "ok":
            print(format_messages(result.messages))
        elif result.status == "deadlock":
            peers = ", ".join(sorted({m.sender for m in result.pending_replies}))
            last_id = result.pending_replies[-1].id
            print(
                f"DEADLOCK_DETECTED: {peers} is also listening and waiting on your reply!\n"
                "Unanswered message(s) you already read:"
            )
            print(format_messages(result.pending_replies))
            print(
                f"Reply first with `hey reply -f {name} {last_id} \"<message>\"`, "
                "or pass `--force` to wait anyway."
            )
        else:
            print(
                f"NO_NEW_MESSAGES (timeout after {args.timeout:g}s for '{name}'). "
                "Run a single `hey wait` again if still on standby (do not use `while true`)."
            )
    if result.status == "timeout" and args.strict_exit:
        return 124
    if result.status == "deadlock" and args.strict_exit:
        return 125
    return 0


def _cmd_history(store: HeyStore, args: argparse.Namespace) -> int:
    messages = store.history(
        limit=args.limit,
        agent=args.agent,
        thread_id=args.thread,
        channel=args.channel,
    )
    if args.json:
        print(format_json({"status": "ok", "messages": [m.to_dict() for m in messages]}))
    else:
        if not messages:
            print("No messages in history.")
        else:
            print(format_messages(messages, include_date=args.dates))
    return 0


def _cmd_watch(store: HeyStore, args: argparse.Namespace) -> int:
    stop = False

    def _handle_signal(_signum: int, _frame: object) -> None:
        nonlocal stop
        stop = True

    prev_int = signal.signal(signal.SIGINT, _handle_signal)
    prev_term = signal.signal(signal.SIGTERM, _handle_signal)

    try:
        if args.from_start:
            last_id = 0
        elif args.tail > 0:
            recent = store.history(
                limit=args.tail,
                agent=args.agent,
                thread_id=args.thread,
                channel=args.channel,
            )
            for msg in recent:
                if args.json:
                    print(format_json(msg.to_dict()), flush=True)
                else:
                    print(format_message_block(msg), flush=True)
            last_id = recent[-1].id if recent else store.max_message_id()
        else:
            last_id = store.max_message_id()

        if not args.json:
            print(f"Watching {store.db_path} (Ctrl+C to stop)...", file=sys.stderr, flush=True)

        while not stop:
            new_msgs = store.history(
                limit=100,
                agent=args.agent,
                thread_id=args.thread,
                channel=args.channel,
                after_id=last_id,
            )
            for msg in new_msgs:
                last_id = msg.id
                if args.json:
                    print(format_json(msg.to_dict()), flush=True)
                else:
                    print(format_message_block(msg), flush=True)
            time.sleep(args.interval)
    finally:
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)
    return 0


def _cmd_clear(store: HeyStore, args: argparse.Namespace) -> int:
    if args.older_than is None and not args.all:
        raise HeyError("Specify --all or --older-than <days> to clear messages.")
    result = store.clear(older_than_days=args.older_than, purge_agents=args.agents)
    if args.json:
        print(format_json({"status": "ok", **result}))
    else:
        print(
            f"Deleted {result['deleted_messages']} message(s)"
            + (f" and {result['deleted_agents']} agent(s)" if args.agents else "")
            + "."
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db",
        default=argparse.SUPPRESS,
        help="Path to SQLite database (default: $HEY_DB or ~/.local/share/hey/hey.db)",
    )
    common.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Output machine-readable JSON",
    )

    parser = argparse.ArgumentParser(
        prog="hey",
        description="Zero-dependency CLI chat tool for AI agents (agy, codex, etc.).",
    )
    parser.add_argument("--version", action="version", version=f"hey {__version__}")
    parser.add_argument(
        "--db",
        default=None,
        help="Path to SQLite database (default: $HEY_DB or ~/.local/share/hey/hey.db)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Output machine-readable JSON",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # join
    p_join = sub.add_parser(
        "join",
        parents=[common],
        help="Register or update an agent name",
    )
    p_join.add_argument("name", help="Agent name (e.g. architect, coder, reviewer)")
    p_join.add_argument("--role", default=None, help="Short description of this agent's role")
    p_join.add_argument("--client", default=None, help="Client type (e.g. agy, codex, claude)")
    p_join.add_argument("--cwd", default=None, help="Working directory (defaults to current dir)")
    p_join.set_defaults(func=_cmd_join)

    # leave
    p_leave = sub.add_parser(
        "leave",
        parents=[common],
        help="Mark an agent offline (or remove it)",
    )
    p_leave.add_argument("name", nargs="?", default=None, help="Agent name (or $HEY_AGENT)")
    p_leave.add_argument("--purge", action="store_true", help="Delete agent record completely")
    p_leave.set_defaults(func=_cmd_leave)

    # who / ls / agents
    p_who = sub.add_parser(
        "who",
        aliases=["ls", "agents"],
        parents=[common],
        help="List registered agents and unread counts",
    )
    p_who.add_argument("--all", action="store_true", help="Include offline agents")
    p_who.set_defaults(func=_cmd_who)

    # send
    p_send = sub.add_parser(
        "send",
        aliases=["to", "say"],
        parents=[common],
        help="Send a message to an agent, 'all', or '#channel'",
    )
    p_send.add_argument("to", help="Recipient agent name, 'all', or '#channel'")
    p_send.add_argument("message", nargs="*", help="Message body (or '-' to read from stdin)")
    p_send.add_argument("-f", "--from", dest="sender", default=None, help="Sender name (or $HEY_AGENT)")
    p_send.add_argument("-t", "--thread", default=None, help="Thread ID to group related messages")
    p_send.add_argument("-r", "--reply-to", type=int, default=None, help="Message ID being replied to")
    p_send.add_argument("--stdin", action="store_true", help="Read message body from stdin")
    p_send.add_argument(
        "-w",
        "--wait",
        action="store_true",
        help="Wait for a reply from the recipient",
    )
    p_send.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Wait timeout in seconds when --wait is set (default: 60)",
    )
    p_send.add_argument("--interval", type=float, default=0.25, help="Poll interval when waiting")
    p_send.add_argument("--strict-exit", action="store_true", help="Exit 124 on wait timeout")
    p_send.set_defaults(func=_cmd_send)

    # reply
    p_reply = sub.add_parser(
        "reply",
        parents=[common],
        help="Reply directly to a message ID (preserves thread)",
    )
    p_reply.add_argument("message_id", type=int, help="Message ID to reply to")
    p_reply.add_argument("message", nargs="*", help="Reply text (or '-' to read from stdin)")
    p_reply.add_argument("-f", "--from", dest="sender", default=None, help="Sender name (or $HEY_AGENT)")
    p_reply.add_argument("--stdin", action="store_true", help="Read reply body from stdin")
    p_reply.add_argument(
        "-w",
        "--wait",
        action="store_true",
        help="Wait for a follow-up reply",
    )
    p_reply.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Wait timeout in seconds when --wait is set (default: 60)",
    )
    p_reply.add_argument("--interval", type=float, default=0.25, help="Poll interval when waiting")
    p_reply.add_argument("--strict-exit", action="store_true", help="Exit 124 on wait timeout")
    p_reply.set_defaults(func=_cmd_reply)

    # inbox / read / check
    p_inbox = sub.add_parser(
        "inbox",
        aliases=["read", "check"],
        parents=[common],
        help="Read messages addressed to an agent",
    )
    p_inbox.add_argument("name", nargs="?", default=None, help="Agent name (or $HEY_AGENT)")
    p_inbox.add_argument("--all", action="store_true", help="Include already-read messages")
    p_inbox.add_argument("--pending", action="store_true", help="Show read messages with no reply yet")
    p_inbox.add_argument("-f", "--from", dest="sender", default=None, help="Filter by sender")
    p_inbox.add_argument("-t", "--thread", default=None, help="Filter by thread ID")
    p_inbox.add_argument("-c", "--channel", default=None, help="Read from a '#channel' instead of DM inbox")
    p_inbox.add_argument("--peek", action="store_true", help="Do not mark messages as read")
    p_inbox.add_argument("-n", "--limit", type=int, default=50, help="Maximum messages to return")
    p_inbox.set_defaults(func=_cmd_inbox)

    # wait / listen
    p_wait = sub.add_parser(
        "wait",
        aliases=["listen"],
        parents=[common],
        help="Block until new unread message(s) arrive",
    )
    p_wait.add_argument("name", nargs="?", default=None, help="Agent name (or $HEY_AGENT)")
    p_wait.add_argument("--timeout", type=float, default=60.0, help="Max seconds to wait (default: 60)")
    p_wait.add_argument("--interval", type=float, default=0.25, help="Poll interval in seconds")
    p_wait.add_argument("-f", "--from", dest="sender", default=None, help="Only wake on messages from sender")
    p_wait.add_argument("-t", "--thread", default=None, help="Only wake on messages in thread")
    p_wait.add_argument("-c", "--channel", default=None, help="Listen on a '#channel'")
    p_wait.add_argument("--peek", action="store_true", help="Do not mark messages as read")
    p_wait.add_argument("--force", action="store_true", help="Wait even if a listening peer is awaiting your reply")
    p_wait.add_argument("--strict-exit", action="store_true", help="Exit 124 on timeout, 125 on deadlock")
    p_wait.set_defaults(func=_cmd_wait)

    # history / log
    p_hist = sub.add_parser(
        "history",
        aliases=["log"],
        parents=[common],
        help="View recent message history",
    )
    p_hist.add_argument("-n", "--limit", type=int, default=30, help="Max messages to show")
    p_hist.add_argument("-a", "--agent", default=None, help="Filter by agent (sender or recipient)")
    p_hist.add_argument("-t", "--thread", default=None, help="Filter by thread ID")
    p_hist.add_argument("-c", "--channel", default=None, help="Filter by '#channel'")
    p_hist.add_argument("--dates", action="store_true", help="Include YYYY-MM-DD in timestamps")
    p_hist.set_defaults(func=_cmd_history)

    # watch
    p_watch = sub.add_parser(
        "watch",
        parents=[common],
        help="Live-tail all agent messages in the terminal",
    )
    p_watch.add_argument("-a", "--agent", default=None, help="Filter by agent")
    p_watch.add_argument("-t", "--thread", default=None, help="Filter by thread ID")
    p_watch.add_argument("-c", "--channel", default=None, help="Filter by '#channel'")
    p_watch.add_argument("--tail", type=int, default=10, help="Show last N messages first (default: 10)")
    p_watch.add_argument("--from-start", action="store_true", help="Replay all existing messages first")
    p_watch.add_argument("--interval", type=float, default=0.3, help="Poll interval in seconds")
    p_watch.set_defaults(func=_cmd_watch)

    # clear
    p_clear = sub.add_parser(
        "clear",
        parents=[common],
        help="Clear old or all messages",
    )
    p_clear.add_argument("--all", action="store_true", help="Delete all messages")
    p_clear.add_argument("--older-than", type=float, default=None, help="Delete messages older than N days")
    p_clear.add_argument("--agents", action="store_true", help="Also purge registered agents")
    p_clear.set_defaults(func=_cmd_clear)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        store = HeyStore(args.db)
        return args.func(store, args)
    except HeyError as exc:
        if getattr(args, "json", False):
            print(format_json({"status": "error", "error": str(exc)}))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
