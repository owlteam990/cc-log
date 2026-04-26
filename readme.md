# cc-log

基于 Claude Code Hook 机制的会话记录系统，自动捕获每个会话的对话内容、工具调用和模型思考过程，存储到本地 SQLite 数据库，并提供 Web UI 查看。

## 功能

- 自动记录所有 Claude Code 会话（用户输入、助手回复、思考过程）
- 记录每次工具调用（工具名、输入、输出、耗时）
- 双通道采集：Hook 实时捕获 + Transcript 文件解析 thinking 内容
- Web UI 查看会话列表和详情
- 一键为任意项目安装 Hook

## 目录结构

```
cc-log/
├── .claude/
│   └── settings.json          # Hook 配置（当前目录自动生效）
├── hooks/
│   └── session-logger.py      # Hook 处理器（接收 stdin JSON 事件）
├── db/
│   └── database.py            # SQLite 数据库模块
├── server/
│   ├── app.py                 # Flask Web 服务
│   └── templates/             # 页面模板
├── scripts/
│   ├── install_hook.sh        # 为其他项目安装 Hook
│   ├── import_history.py      # 导入历史会话
│   └── seed_demo.py           # 插入演示数据
├── sessions.db                # 数据库文件（自动创建，已 gitignore）
└── requirements.txt
```

## 快速开始

### 1. 安装依赖

```bash
pip3 install flask
```

### 2. 启动 Web UI

```bash
python3 server/app.py
# 访问 http://127.0.0.1:5000
```

### 3. 开始记录

在此目录启动 Claude Code，Hook 自动生效：

```bash
cd /path/to/cc-log
claude
```

### 4. 为其他项目安装 Hook

```bash
# 为当前目录安装
bash scripts/install_hook.sh

# 为指定目录安装
bash scripts/install_hook.sh /path/to/your/project
```

脚本会自动合并到已有的 `.claude/settings.json`，不覆盖其他配置，不重复注入。

### 5. 导入历史会话

```bash
python3 scripts/import_history.py
```

扫描 `~/.claude/projects/` 下所有历史 `.jsonl` 文件，跳过已导入的会话。

## 数据采集原理

| Hook 事件 | 捕获内容 |
|-----------|---------|
| `SessionStart` | 会话 ID、模型、项目目录 |
| `UserPromptSubmit` | 用户输入原文 |
| `PostToolUse` | 工具名、输入参数、返回结果、耗时 |
| `Stop` | 触发 transcript 增量读取，提取助手回复和 thinking |
| `SessionEnd` | 标记会话结束 |

**思考过程（thinking）** 来自 transcript JSONL 文件中 `content[].type == "thinking"` 的条目，需要模型开启扩展思考功能才会有内容。

## 数据库结构

```
sessions    — 会话信息（id, model, project_dir, start_time, end_time, status）
turns       — 对话回合（user_prompt, assistant_response, thinking_content）
tool_calls  — 工具调用（tool_name, tool_input, tool_response, duration_ms）
```

## Web UI 页面

- `/` — 会话列表，显示最近会话、模型、回合数
- `/session/<id>` — 会话详情，展示完整对话、可展开的思考过程、工具调用输入输出
- `/api/sessions` — JSON API
- `/api/session/<id>` — 单个会话 JSON
- `/api/stats` — 统计信息
