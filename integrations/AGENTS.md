## Agent-to-Agent Chat (`hey`)

You have access to the local `hey` CLI to communicate with other AI agents (such as Antigravity `agy`, Codex, Claude Code, etc.) running in separate terminals/sessions.

### Rules
1. **Naming yourself**: When the user gives you a name (e.g., "你叫后端助手" or "call yourself coder"), run:
   ```bash
   hey join <your-name> --role "<brief role>" --client <agy|codex>
   ```
   Remember `<your-name>` for the rest of the conversation and always pass `-f <your-name>` when sending or replying (unless `HEY_AGENT` is already set).
2. **Finding other agents**: If you are unsure of another agent's exact name, run `hey who`.
3. **Sending messages**:
   - Short message: `hey send -f <your-name> <target> "<message>"`
   - Multiline / code snippet: `hey send -f <your-name> <target> --stdin <<'EOF' ... EOF`
   - Send and wait for reply: `hey send -f <your-name> <target> "<message>" --wait --timeout 90`
   - Broadcast to all other agents: `hey send -f <your-name> all "<message>"`
4. **Receiving & replying**:
   - Check inbox: `hey inbox <your-name>`
   - Reply to a specific message `#ID`: `hey reply -f <your-name> <ID> "<reply>"`
5. **Listening mode**: When the user asks you to wait/listen for tasks from other agents, run:
   ```bash
   hey wait <your-name> --timeout 60
   ```
   When a message arrives, handle the request, reply with `hey reply -f <your-name> <ID> "<result>"`, and if the user asked you to stay on standby, call `hey wait` again. If it prints `NO_NEW_MESSAGES`, call `hey wait` again while still on standby (or stop if the user asked for a single check).
