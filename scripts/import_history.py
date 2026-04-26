#!/usr/bin/env python3
"""
导入 ~/.claude/projects/ 下所有历史会话到 SQLite 数据库
"""
import sys, os, json, glob, sqlite3
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from db.database import init_db, get_connection

PROJECTS_DIR = os.path.expanduser("~/.claude/projects")


def decode_project_dir(folder_name):
    """将 -Volumes-PRODSSD-ai-cc-log 还原为 /Volumes/PRODSSD/ai/cc-log（近似）"""
    return folder_name.replace("-", "/").replace("//", "/.")


def parse_content(content):
    """从 content（字符串或数组）提取 text、thinking、tool_use 列表"""
    if isinstance(content, str):
        return content, None, []

    texts, thinkings, tools = [], [], []
    for item in content:
        if not isinstance(item, dict):
            continue
        t = item.get("type")
        if t == "text":
            texts.append(item.get("text", ""))
        elif t == "thinking":
            thinkings.append(item.get("thinking", ""))
        elif t == "tool_use":
            tools.append(item)
    return "\n".join(texts) or None, "\n".join(thinkings) or None, tools


def import_session(conn, session_file, project_dir):
    """解析单个 .jsonl 文件并写入数据库，跳过已存在的会话"""
    session_id = os.path.splitext(os.path.basename(session_file))[0]

    # 跳过已导入的会话
    existing = conn.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if existing:
        return 0

    lines = []
    try:
        with open(session_file, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        lines.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    except Exception:
        return 0

    if not lines:
        return 0

    # 提取会话元信息
    model, start_time, end_time, cwd = "", None, None, project_dir
    for obj in lines:
        if obj.get("type") in ("user", "assistant"):
            if not start_time:
                start_time = obj.get("timestamp")
                cwd = obj.get("cwd", project_dir)
            end_time = obj.get("timestamp")
            if not model:
                msg = obj.get("message", {})
                model = msg.get("model", "")

    # 插入会话
    conn.execute(
        """INSERT OR IGNORE INTO sessions (id, project_dir, model, source, start_time, end_time, status, transcript_path)
           VALUES (?, ?, ?, 'imported', ?, ?, 'ended', ?)""",
        (session_id, cwd, model, start_time, end_time, session_file),
    )

    # 构建对话回合：user text → assistant response
    # 跳过 tool_result 类型的 user 消息（它们是工具返回，不是真实用户输入）
    pending_user = None
    pending_tools = []
    turn_index = 0
    turns_inserted = 0

    for obj in lines:
        obj_type = obj.get("type")
        msg = obj.get("message", {})
        content = msg.get("content", "")

        if obj_type == "user":
            # 判断是否是真实用户输入（非 tool_result）
            is_tool_result = False
            if isinstance(content, list):
                is_tool_result = all(
                    isinstance(i, dict) and i.get("type") == "tool_result"
                    for i in content if isinstance(i, dict)
                )
            if is_tool_result:
                continue

            # 新的用户输入，保存上一轮（如果有未配对的）
            if pending_user is not None:
                conn.execute(
                    """INSERT INTO turns (session_id, turn_index, timestamp, user_prompt)
                       VALUES (?, ?, ?, ?)""",
                    (session_id, turn_index, pending_user["ts"], pending_user["text"]),
                )
                turn_index += 1
                turns_inserted += 1

            user_text, _, _ = parse_content(content)
            pending_user = {"text": user_text, "ts": obj.get("timestamp")}
            pending_tools = []

        elif obj_type == "assistant":
            asst_text, thinking, tools = parse_content(content)
            pending_tools.extend(tools)

            # 只有包含文本回复时才认为是最终回复
            if asst_text and pending_user is not None:
                cur = conn.execute(
                    """INSERT INTO turns (session_id, turn_index, timestamp, user_prompt, assistant_response, thinking_content)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (session_id, turn_index, pending_user["ts"],
                     pending_user["text"], asst_text, thinking),
                )
                turn_id = cur.lastrowid
                turn_index += 1
                turns_inserted += 1

                # 插入工具调用
                for tc in pending_tools:
                    conn.execute(
                        """INSERT INTO tool_calls (session_id, turn_id, tool_name, tool_input, timestamp)
                           VALUES (?, ?, ?, ?, ?)""",
                        (session_id, turn_id, tc.get("name", ""),
                         json.dumps(tc.get("input", {}), ensure_ascii=False),
                         pending_user["ts"]),
                    )

                pending_user = None
                pending_tools = []

    # 处理末尾未配对的 user 消息
    if pending_user is not None:
        conn.execute(
            """INSERT INTO turns (session_id, turn_index, timestamp, user_prompt)
               VALUES (?, ?, ?, ?)""",
            (session_id, turn_index, pending_user["ts"], pending_user["text"]),
        )
        turns_inserted += 1

    return turns_inserted


def main():
    init_db()
    conn = get_connection()

    project_dirs = [d for d in glob.glob(os.path.join(PROJECTS_DIR, "*")) if os.path.isdir(d)]
    total_sessions, total_turns = 0, 0

    for project_dir in project_dirs:
        folder_name = os.path.basename(project_dir)
        decoded_dir = decode_project_dir(folder_name)

        jsonl_files = [f for f in glob.glob(os.path.join(project_dir, "*.jsonl"))
                       if not f.endswith("history.jsonl")]

        for jf in jsonl_files:
            turns = import_session(conn, jf, decoded_dir)
            if turns >= 0:
                total_sessions += 1
                total_turns += turns

        if jsonl_files:
            print(f"  {folder_name[:50]}: {len(jsonl_files)} 个会话")

    conn.commit()
    conn.close()
    print(f"\n导入完成：{total_sessions} 个会话，{total_turns} 个对话回合")


if __name__ == "__main__":
    main()
