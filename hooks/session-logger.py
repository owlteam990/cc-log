#!/usr/bin/env python3
"""
Claude Code Hook 处理器 — 双通道混合采集
=========================================
- Hook 事件通道：实时捕获 SessionStart / UserPromptSubmit / PostToolUse / Stop / SessionEnd
- Transcript 通道：Stop 事件触发时增量读取 JSONL 文件，提取 thinking + assistant 回复
"""

import sys
import json
import os
import time

# 确保能找到 db 模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")

from db.database import (
    init_db, create_session, end_session, get_session,
    create_turn, get_current_turn_id, update_turn_response, clear_current_turn,
    record_tool_call, get_transcript_offset, set_transcript_offset,
    DEFAULT_DB_PATH,
)


def read_transcript_increment(session_id, transcript_path, last_offset):
    """
    增量读取 transcript JSONL 文件，提取最新的 assistant 消息。
    返回 (assistant_text, thinking_text, new_offset)。
    """
    if not transcript_path or not os.path.exists(transcript_path):
        return None, None, last_offset

    file_size = os.path.getsize(transcript_path)
    if file_size <= last_offset:
        return None, None, last_offset

    # 最多重试 3 次，处理文件正在写入的情况
    for attempt in range(3):
        try:
            with open(transcript_path, "r", encoding="utf-8") as f:
                f.seek(last_offset)
                new_lines = f.read()
                new_offset = f.tell()
            break
        except Exception:
            if attempt < 2:
                time.sleep(0.3)
            else:
                return None, None, last_offset

    if not new_lines.strip():
        return None, None, last_offset

    assistant_texts = []
    thinking_texts = []

    for line in new_lines.strip().split("\n"):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        # 处理 assistant 类型消息
        if obj.get("type") == "assistant":
            msg = obj.get("message", {})
            content = msg.get("content", [])
            if not isinstance(content, list):
                continue

            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text" and item.get("text"):
                    assistant_texts.append(item["text"])
                elif item.get("type") == "thinking" and item.get("thinking"):
                    thinking_texts.append(item["thinking"])

    assistant_text = "\n".join(assistant_texts) if assistant_texts else None
    thinking_text = "\n".join(thinking_texts) if thinking_texts else None

    return assistant_text, thinking_text, new_offset


def handle_event(event):
    """根据事件类型分发处理"""
    event_name = event.get("hook_event_name", "")
    session_id = event.get("session_id", "")
    transcript_path = event.get("transcript_path", "")
    cwd = event.get("cwd", "")

    if not session_id:
        print(json.dumps({"error": "missing session_id"}), file=sys.stderr)
        sys.exit(1)

    if event_name == "SessionStart":
        handle_session_start(event, session_id, cwd, transcript_path)

    elif event_name == "UserPromptSubmit":
        handle_user_prompt(event, session_id)

    elif event_name == "PostToolUse":
        handle_post_tool(event, session_id)

    elif event_name == "PostToolUseFailure":
        handle_post_tool(event, session_id, success=False)

    elif event_name == "Stop":
        handle_stop(event, session_id, transcript_path)

    elif event_name == "SessionEnd":
        handle_session_end(session_id)

    # 其他事件忽略，静默成功退出


def handle_session_start(event, session_id, cwd, transcript_path):
    """SessionStart: 初始化会话记录"""
    model = event.get("model", "")
    source = event.get("source", "")
    create_session(session_id, cwd, model, source, transcript_path)


def handle_user_prompt(event, session_id):
    """UserPromptSubmit: 创建回合记录，存储用户输入"""
    prompt = event.get("prompt", "")
    if prompt:
        create_turn(session_id, prompt)


def handle_post_tool(event, session_id, success=True):
    """PostToolUse / PostToolUseFailure: 记录工具调用"""
    tool_name = event.get("tool_name", "")
    tool_input = event.get("tool_input", {})
    tool_response = event.get("tool_response", {})
    duration_ms = event.get("duration_ms", 0)

    turn_id = get_current_turn_id(session_id)
    record_tool_call(session_id, turn_id, tool_name, tool_input, tool_response, duration_ms, success)


def handle_stop(event, session_id, transcript_path):
    """Stop: 读取 transcript 增量，提取 thinking + assistant 回复"""
    turn_id = get_current_turn_id(session_id)
    if not turn_id:
        return  # 没有对应的 user turn，可能是系统消息

    last_offset = get_transcript_offset(session_id)

    # 短暂延时，确保 transcript 写入完毕
    time.sleep(0.3)

    assistant_text, thinking_text, new_offset = read_transcript_increment(
        session_id, transcript_path, last_offset
    )

    if assistant_text or thinking_text:
        update_turn_response(turn_id, assistant_text, thinking_text)

    if new_offset != last_offset:
        set_transcript_offset(session_id, new_offset)

    clear_current_turn(session_id)


def handle_session_end(session_id):
    """SessionEnd: 标记会话结束"""
    end_session(session_id)


def main():
    init_db()

    try:
        raw = sys.stdin.read()
        if not raw.strip():
            print(json.dumps({"error": "empty stdin"}), file=sys.stderr)
            sys.exit(0)

        event = json.loads(raw)
    except json.JSONDecodeError as e:
        print(json.dumps({"error": f"json decode: {e}"}), file=sys.stderr)
        sys.exit(0)

    try:
        handle_event(event)
    except Exception as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(0)  # 非阻塞，hook 失败不中断 Claude

    # 输出空 JSON 对象表示成功（某些 hook 需要 stdout）
    print("{}")


if __name__ == "__main__":
    main()
