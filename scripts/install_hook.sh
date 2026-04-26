#!/usr/bin/env bash
# 将 cc-log 的 session-logger hook 注入到任意 Claude Code 项目
# 用法: ./scripts/install_hook.sh [目标项目目录]
# 不传参数则注入到当前目录

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TARGET_DIR="${1:-$(pwd)}"
SETTINGS_FILE="$TARGET_DIR/.claude/settings.json"
HOOK_CMD="python3 \"$SCRIPT_DIR/hooks/session-logger.py\""

mkdir -p "$TARGET_DIR/.claude"

python3 - "$SETTINGS_FILE" "$HOOK_CMD" <<'PYEOF'
import sys, json

settings_path = sys.argv[1]
hook_cmd = sys.argv[2]

import os
settings = {}
if os.path.exists(settings_path):
    with open(settings_path) as f:
        settings = json.load(f)

hooks = settings.setdefault("hooks", {})

events = {
    "SessionStart":       {"timeout": 10},
    "UserPromptSubmit":   {"timeout": 10},
    "PostToolUse":        {"timeout": 10, "async": True},
    "PostToolUseFailure": {"timeout": 10, "async": True},
    "Stop":               {"timeout": 15},
    "SessionEnd":         {"timeout": 10},
}

for event, extra in events.items():
    entry = {"type": "command", "command": hook_cmd, **extra}
    group = hooks.setdefault(event, [{"hooks": []}])
    # 避免重复注入
    existing_cmds = [h.get("command") for g in group for h in g.get("hooks", [])]
    if hook_cmd not in existing_cmds:
        group[0].setdefault("hooks", []).append(entry)

with open(settings_path, "w") as f:
    json.dump(settings, f, indent=2, ensure_ascii=False)

print(f"已合并 hooks 到: {settings_path}")
PYEOF
