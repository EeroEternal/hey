"""End-to-end and unit tests for `hey`."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin" / "hey"
sys.path.insert(0, str(ROOT / "src"))

from hey.store import HeyError, HeyStore  # noqa: E402


class TestHeyStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "hey.db"
        self.store = HeyStore(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_join_who_leave_and_unicode_names(self) -> None:
        a1 = self.store.join("architect", role="system design", client="agy", cwd="/tmp/a")
        self.assertEqual(a1.name, "architect")
        self.assertEqual(a1.status, "online")

        a2 = self.store.join("café-ui", role="UI", client="codex", cwd="/tmp/b")
        self.assertEqual(a2.name, "café-ui")

        agents = self.store.list_agents()
        self.assertEqual({a.name for a in agents}, {"architect", "café-ui"})

        self.assertTrue(self.store.leave("architect"))
        online = self.store.list_agents(include_offline=False)
        self.assertEqual([a.name for a in online], ["café-ui"])
        all_agents = self.store.list_agents(include_offline=True)
        self.assertEqual(len(all_agents), 2)

        self.assertTrue(self.store.leave("architect", purge=True))
        self.assertEqual(len(self.store.list_agents(include_offline=True)), 1)

    def test_name_validation(self) -> None:
        for bad in ["", "   ", "all", "ALL", "#dev", "a b", "foo/bar", "x" * 49]:
            with self.assertRaises(HeyError):
                self.store.join(bad)

    def test_direct_message_prequeue_peek_and_reply(self) -> None:
        self.store.join("alice", client="agy")
        # Send before bob joins — message should still queue
        msg, known = self.store.send(sender="alice", recipient="bob", body="please fix login")
        self.assertFalse(known)
        self.assertEqual(msg.sender, "alice")
        self.assertEqual(msg.recipient, "bob")

        bob = self.store.join("bob", client="codex")
        self.assertEqual(bob.unread, 1)

        # Peek does not mark read
        peeked = self.store.read_inbox("bob", mark_read=False)
        self.assertEqual(len(peeked), 1)
        self.assertFalse(peeked[0].read)

        # Real read marks as read
        received = self.store.read_inbox("bob", mark_read=True)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].body, "please fix login")
        self.assertEqual(self.store.read_inbox("bob", unread_only=True), [])

        # Reply preserves thread_id and reply_to
        rep, rep_known = self.store.reply(sender="bob", message_id=msg.id, body="fixed it!")
        self.assertTrue(rep_known)
        self.assertEqual(rep.recipient, "alice")
        self.assertEqual(rep.thread_id, msg.thread_id)
        self.assertEqual(rep.reply_to, msg.id)

        alice_msgs = self.store.read_inbox("alice")
        self.assertEqual(len(alice_msgs), 1)
        self.assertEqual(alice_msgs[0].body, "fixed it!")

    def test_broadcast_and_channels(self) -> None:
        self.store.join("alice")
        self.store.join("bob")
        self.store.join("carol")

        # Wait briefly so joined_at < broadcast created_at
        time.sleep(0.01)
        bcast, known = self.store.send(sender="alice", recipient="all", body="standup now")
        self.assertTrue(known)

        # Sender should not get own broadcast in unread inbox
        self.assertEqual(self.store.read_inbox("alice"), [])
        # Both bob and carol should independently receive it
        self.assertEqual([m.id for m in self.store.read_inbox("bob")], [bcast.id])
        self.assertEqual([m.id for m in self.store.read_inbox("carol")], [bcast.id])
        # Second read is empty
        self.assertEqual(self.store.read_inbox("bob"), [])

        # Late joiner should not get old broadcasts in unread inbox
        time.sleep(0.01)
        self.store.join("dave")
        self.assertEqual(self.store.read_inbox("dave"), [])

        # Channel message stays out of DM inbox, visible in channel inbox
        ch_msg, _ = self.store.send(sender="alice", recipient="#backend", body="deploy v2")
        self.assertEqual(self.store.read_inbox("bob"), [])
        ch_inbox = self.store.read_inbox("bob", channel="#backend")
        self.assertEqual([m.id for m in ch_inbox], [ch_msg.id])

    def test_wait_wakes_on_message_and_resets_status(self) -> None:
        self.store.join("bob")
        self.store.join("alice")

        def send_later() -> None:
            time.sleep(0.15)
            self.store.send(sender="alice", recipient="bob", body="wake up!")

        t = threading.Thread(target=send_later, daemon=True)
        t.start()
        msgs = self.store.wait_for_messages("bob", timeout=3.0, interval=0.05)
        t.join()

        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].body, "wake up!")

        # Status restored to online after wait returns
        agents = {a.name: a for a in self.store.list_agents()}
        self.assertEqual(agents["bob"].status, "online")

    def test_concurrent_writes(self) -> None:
        self.store.join("hub")
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            try:
                local = HeyStore(self.db_path)
                for j in range(10):
                    local.send(sender=f"w{idx}", recipient="hub", body=f"msg-{idx}-{j}")
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        msgs = self.store.read_inbox("hub", limit=100)
        self.assertEqual(len(msgs), 60)


class TestHeyCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "cli.db"

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def run_hey(
        self,
        *args: str,
        env_extra: dict[str, str] | None = None,
        stdin_text: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HEY_DB"] = str(self.db_path)
        env.pop("HEY_AGENT", None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, str(BIN), *args],
            input=stdin_text,
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )

    def test_cli_full_flow_and_json_flags(self) -> None:
        r = self.run_hey("join", "agy-arch", "--role", "architect", "--client", "agy", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["agent"]["name"], "agy-arch")

        # Global --json before subcommand also works
        r = self.run_hey("--json", "who")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)["agents"]), 1)

        # Multiline send via stdin + HEY_AGENT
        r = self.run_hey(
            "send",
            "codex-dev",
            "--stdin",
            "--json",
            env_extra={"HEY_AGENT": "agy-arch"},
            stdin_text="line1\nline2\n",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        sent = json.loads(r.stdout)["message"]
        self.assertEqual(sent["body"], "line1\nline2")
        self.assertEqual(sent["sender"], "agy-arch")

        # Recipient reads inbox
        r = self.run_hey("inbox", "codex-dev", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        inbox = json.loads(r.stdout)["messages"]
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0]["body"], "line1\nline2")

        # History & clear
        r = self.run_hey("history", "--json")
        self.assertEqual(len(json.loads(r.stdout)["messages"]), 1)

        r = self.run_hey("clear", "--all", "--agents", "--json")
        self.assertEqual(json.loads(r.stdout)["deleted_messages"], 1)

    def test_cli_send_wait_and_timeout(self) -> None:
        self.run_hey("join", "alice")
        self.run_hey("join", "bob")

        # Timeout returns 0 by default, 124 with --strict-exit
        r = self.run_hey("wait", "bob", "--timeout", "0.1", "--interval", "0.05")
        self.assertEqual(r.returncode, 0)
        self.assertIn("NO_NEW_MESSAGES", r.stdout)

        r = self.run_hey("wait", "bob", "--timeout", "0.1", "--interval", "0.05", "--strict-exit")
        self.assertEqual(r.returncode, 124)

        # send --wait wakes up when bob responds via plain `hey send` (even without `hey reply`)
        def bob_replies() -> None:
            time.sleep(0.2)
            self.run_hey("send", "-f", "bob", "alice", "all done!")

        t = threading.Thread(target=bob_replies, daemon=True)
        t.start()
        r = self.run_hey(
            "send",
            "-f",
            "alice",
            "bob",
            "please run tests",
            "--wait",
            "--timeout",
            "3",
            "--interval",
            "0.05",
            "--json",
        )
        t.join()
        self.assertEqual(r.returncode, 0, r.stderr)
        payload = json.loads(r.stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["replies"][0]["body"], "all done!")

    def test_pending_reply_hint_and_deadlock_detection(self) -> None:
        self.run_hey("join", "agy-do")
        self.run_hey("join", "codex-review")

        # agy-do sends #1, codex-review reads it without replying
        r = self.run_hey("send", "-f", "agy-do", "codex-review", "which P0 first?", "--json")
        msg_id = json.loads(r.stdout)["message"]["id"]
        self.run_hey("inbox", "codex-review")

        # Next inbox check shows no unread, plus pending reply hint
        r = self.run_hey("inbox", "codex-review")
        self.assertEqual(r.returncode, 0)
        self.assertIn("No unread messages", r.stdout)
        self.assertIn("Unanswered message(s)", r.stdout)
        self.assertIn(f"#{msg_id}", r.stdout)

        # Explicit --pending returns the unanswered message
        r = self.run_hey("inbox", "codex-review", "--pending", "--json")
        pending = json.loads(r.stdout)["pending_replies"]
        self.assertEqual([m["id"] for m in pending], [msg_id])

        # Order 1: agy-do is already listening -> codex-review calling `hey wait` immediately breaks deadlock
        store = HeyStore(self.db_path)
        store.set_status("agy-do", "listening")

        r = self.run_hey("wait", "codex-review", "--timeout", "5", "--interval", "0.05")
        self.assertEqual(r.returncode, 0)
        self.assertIn("DEADLOCK_DETECTED", r.stdout)
        self.assertIn(f"hey reply -f codex-review {msg_id}", r.stdout)

        r = self.run_hey(
            "wait",
            "codex-review",
            "--timeout",
            "5",
            "--interval",
            "0.05",
            "--strict-exit",
            "--json",
        )
        self.assertEqual(r.returncode, 125)
        self.assertEqual(json.loads(r.stdout)["status"], "deadlock")

        # --force bypasses deadlock detection and times out normally
        r = self.run_hey("wait", "codex-review", "--timeout", "0.1", "--interval", "0.05", "--force")
        self.assertEqual(r.returncode, 0)
        self.assertIn("NO_NEW_MESSAGES", r.stdout)

        # Order 2: codex-review starts waiting while agy-do is online, then agy-do starts listening
        store.set_status("agy-do", "online")

        def agy_starts_listening() -> None:
            time.sleep(0.15)
            HeyStore(self.db_path).set_status("agy-do", "listening")

        t = threading.Thread(target=agy_starts_listening, daemon=True)
        t.start()
        r = self.run_hey("wait", "codex-review", "--timeout", "3", "--interval", "0.05", "--json")
        t.join()
        self.assertEqual(r.returncode, 0)
        self.assertEqual(json.loads(r.stdout)["status"], "deadlock")

        # Once codex-review replies, pending clears and deadlock is gone
        self.run_hey("reply", "-f", "codex-review", str(msg_id), "Start with Evolith P0")
        r = self.run_hey("inbox", "codex-review", "--pending", "--json")
        self.assertEqual(json.loads(r.stdout)["pending_replies"], [])

        store.set_status("agy-do", "listening")
        r = self.run_hey("wait", "codex-review", "--timeout", "0.15", "--interval", "0.05", "--json")
        self.assertEqual(json.loads(r.stdout)["status"], "timeout")


if __name__ == "__main__":
    unittest.main()
