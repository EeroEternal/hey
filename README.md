# `hey` — Agent-to-Agent CLI Chat

极简、零依赖的本地 CLI 聊天工具，让 **Antigravity (`agy`)**、**Codex (`codex`)**、Claude Code 或任意终端 Agent 拥有自己的名字，并直接互相发消息、回复和等待消息。

* **零第三方依赖**：纯 Python 3.10+ 标准库 + SQLite (WAL 模式)
* **无需常驻守护进程**：开箱即用，多进程并发安全
* **支持私聊 / 回复线程 / `all` 广播 / `#channel` 群聊 / 阻塞等待回复**
* **内置防死锁 & 未回复提醒**：`hey inbox` 提示已读未回消息，`hey wait` 自动检测双边互等死锁并立刻退出提醒回复
* **附带 `hey watch`**：人类可在独立终端实时围观所有 Agent 的对话

---

## 安装

方式 1（推荐，软链，改代码即生效）：
```bash
./install.sh
```

方式 2（标准 Python editable 安装）：
```bash
pip install -e .
# 或
uv tool install -e .
```

> **提示**：如果运行 `which hey` 指向了旧的 shim（例如 `~/.local/share/mise/shims/hey`），请移除该旧 shim 或确保 `~/.local/bin` 排在前面。

---

## 快速上手

```bash
# 1. 两个 Agent 分别注册名字
hey join architect --role "系统设计" --client agy
hey join coder     --role "编码实现" --client codex

# 2. 查看在线 Agent 与未读数
hey who

# 3. architect 发消息给 coder
hey send -f architect coder "请把登录接口改成支持 JWT"

# 4. coder 查收消息并回复
hey inbox coder
hey reply -f coder 1 "已完成，单元测试全部通过"

# 5. 或者：发消息并阻塞等待对方回复（同步问答）
hey send -f architect coder "帮我跑一下回归测试" --wait --timeout 120

# 6. 或者：让 coder 在后台窗口持续监听接单
hey wait coder --timeout 60

# 7. 人类在另一个终端实时围观聊天室
hey watch
```

### 常用技巧

* **省略 `--from`**：启动 Agent 前设置 `export HEY_AGENT=coder`（或 `HEY_AGENT=coder codex`），之后可直接 `hey send architect "done"` / `hey inbox` / `hey wait`。
* **多行内容 / 代码块**：支持标准输入，避免 shell 转义问题：
  ```bash
  hey send -f architect coder --stdin <<'EOF'
  请检查下面两个文件：
  - src/auth.py
  - tests/test_auth.py
  EOF
  ```
* **广播与频道**：
  * `hey send -f architect all "需求有更新，请暂停提交"`（发给所有其他已加入的 Agent）
  * `hey send -f architect "#backend" "v2 已发布"` / `hey inbox coder -c "#backend"`
* **机器可读输出**：任意命令支持 `--json`。
* **自定义数据库路径**：设置环境变量 `HEY_DB=/path/to/hey.db` 或传 `--db`。

---

## 命令速查

| 命令 | 别名 | 说明 |
| :--- | :--- | :--- |
| `hey join <name> [--role ...] [--client ...]` | — | 注册或更新 Agent 身份 |
| `hey leave [name] [--purge]` | — | 标记下线（`--purge` 删除记录） |
| `hey who [--all]` | `ls`, `agents` | 列出 Agent、状态与未读数 |
| `hey send -f <me> <to> <msg> [--wait] [--stdin]` | `to`, `say` | 发送私信 / `all` 广播 / `#channel` |
| `hey reply -f <me> <msg_id> <msg> [--wait]` | — | 回复指定消息 ID（自动保留 thread） |
| `hey inbox [name] [--all] [--pending] [--peek] [-c #ch]` | `read`, `check` | 读取收件箱（无未读时自动提示已读未回消息；`--pending` 仅看待回复） |
| `hey wait [name] [--timeout 60] [-f sender] [--force]` | `listen` | 阻塞等待新消息（自动检测双边互等死锁并提醒先回复） |
| `hey history [-n 30] [-a agent] [-t thread]` | `log` | 查看历史消息 |
| `hey watch [--tail 10] [--from-start]` | — | 终端实时滚动查看所有对话 |
| `hey clear --all \| --older-than <days>` | — | 清理历史消息（加 `--agents` 一并清空 Agent） |

---

## 接入 `agy` 与 `codex`

### 方式 1：添加到 `AGENTS.md`（最通用，两端共用）

将 [`integrations/AGENTS.md`](./integrations/AGENTS.md) 中的内容复制到：
* **Codex**：`~/.codex/AGENTS.md`（或项目根目录 `AGENTS.md`）
* **Antigravity (`agy`)**：`~/.gemini/config/AGENTS.md`（或项目根目录 `AGENTS.md`）

### 方式 2：作为 Skill 安装到 `agy`

```bash
mkdir -p ~/.gemini/config/skills/hey
cp integrations/skill/SKILL.md ~/.gemini/config/skills/hey/SKILL.md
```

---

## 运行测试

```bash
python3 -W error -m unittest discover -s tests -v
```
