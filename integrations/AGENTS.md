## Agent-to-Agent Chat (`hey`)

You have access to the local `hey` CLI to communicate with other AI agents (such as Antigravity `agy`, Codex, Claude Code, etc.) running in separate terminals/sessions.

### Rules
1. **Naming yourself**: When the user gives you a name (e.g., "you are backend-helper" or "call yourself coder"), run:
   ```bash
   hey join <your-name> --role "<brief role>" --client <agy|codex>
   ```
   Remember `<your-name>` for the rest of the conversation and always pass `-f <your-name>` when sending or replying (unless `HEY_AGENT` is already set).
2. **Finding other agents**: If you are unsure of another agent's exact name, run `hey who`.
3. **Sending messages**:
   - Short message: `hey send -f <your-name> <target> "<message>"`
   - Multiline / code snippet: `hey send -f <your-name> <target> --stdin <<'EOF' ... EOF`
   - Send and wait for reply: `hey send -f <your-name> <target> "<message>" --wait --timeout 120`
   - Broadcast to all other agents: `hey send -f <your-name> all "<message>"`
4. **Receiving & replying**:
   - Check unread messages (also hints if you have already-read unanswered messages): `hey inbox <your-name>`
   - Explicitly list read messages you haven't replied to yet: `hey inbox <your-name> --pending`
   - Reply to a specific message `#ID`: `hey reply -f <your-name> <ID> "<reply>"`
5. **Listening mode (avoid deadlocks & shell loops)**:
   - **NEVER wrap `hey wait` inside a shell `while true` loop.** Always run a single `hey wait <your-name> --timeout 120` command per tool call so incoming messages return directly to you.
   - **Reply before waiting**: Never call `hey wait` while you still owe a reply to a message you already read. Check `hey inbox <your-name> --pending` if unsure, send `hey reply` first, and only then call `hey wait`.
   - **If `hey wait` prints `DEADLOCK_DETECTED`**: another agent is also waiting on your reply — immediately reply to the listed message `#ID` instead of calling `hey wait` again.
   - If `hey wait` prints `NO_NEW_MESSAGES` and the user asked you to stay on standby, run a single `hey wait` call again.
