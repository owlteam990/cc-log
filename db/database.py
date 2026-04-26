"""
SQLite 数据库模块 — 存储会话、对话回合、工具调用记录
"""

import sqlite3
import os
import json

DB_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(os.path.dirname(DB_DIR), "sessions.db")


def get_connection(db_path=None):
    """获取数据库连接，自动启用 WAL 模式和外键"""
    path = db_path or DEFAULT_DB_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db_path=None):
    """初始化数据库表结构"""
    conn = get_connection(db_path)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            project_dir TEXT,
            model TEXT,
            source TEXT,
            start_time TEXT,
            end_time TEXT,
            status TEXT DEFAULT 'active',
            transcript_path TEXT,
            transcript_offset INTEGER DEFAULT 0,
            current_turn_id INTEGER
        );

        CREATE TABLE IF NOT EXISTS turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            turn_index INTEGER DEFAULT 0,
            timestamp TEXT,
            user_prompt TEXT,
            assistant_response TEXT,
            thinking_content TEXT,
            FOREIGN KEY (session_id) REFERENCES sessions(id)
        );

        CREATE TABLE IF NOT EXISTS tool_calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            turn_id INTEGER,
            tool_name TEXT,
            tool_input TEXT,
            tool_response TEXT,
            duration_ms INTEGER,
            timestamp TEXT,
            success INTEGER DEFAULT 1,
            FOREIGN KEY (session_id) REFERENCES sessions(id),
            FOREIGN KEY (turn_id) REFERENCES turns(id)
        );

        CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id, turn_index);
        CREATE INDEX IF NOT EXISTS idx_tool_calls_session ON tool_calls(session_id);
        CREATE INDEX IF NOT EXISTS idx_tool_calls_turn ON tool_calls(turn_id);
    """)
    conn.commit()
    conn.close()


# ─── Session 操作 ────────────────────────────────────────────

def create_session(session_id, project_dir, model, source, transcript_path, db_path=None):
    """SessionStart 时创建会话记录"""
    conn = get_connection(db_path)
    conn.execute(
        """INSERT OR REPLACE INTO sessions (id, project_dir, model, source, start_time, status, transcript_path)
           VALUES (?, ?, ?, ?, datetime('now'), 'active', ?)""",
        (session_id, project_dir, model, source, transcript_path),
    )
    conn.commit()
    conn.close()


def end_session(session_id, db_path=None):
    """SessionEnd 时标记会话结束"""
    conn = get_connection(db_path)
    conn.execute(
        "UPDATE sessions SET end_time = datetime('now'), status = 'ended' WHERE id = ?",
        (session_id,),
    )
    conn.commit()
    conn.close()


def get_session(session_id, db_path=None):
    """获取单个会话信息"""
    conn = get_connection(db_path)
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_sessions(limit=50, offset=0, db_path=None):
    """列出最近会话"""
    conn = get_connection(db_path)
    rows = conn.execute(
        """SELECT s.*, COUNT(t.id) as turn_count
           FROM sessions s LEFT JOIN turns t ON t.session_id = s.id
           GROUP BY s.id
           ORDER BY s.start_time DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Turn 操作 ───────────────────────────────────────────────

def create_turn(session_id, user_prompt, db_path=None):
    """UserPromptSubmit 时创建对话回合，返回 turn_id"""
    conn = get_connection(db_path)
    cur = conn.execute(
        """INSERT INTO turns (session_id, timestamp, user_prompt)
           VALUES (?, datetime('now'), ?)""",
        (session_id, user_prompt),
    )
    turn_id = cur.lastrowid

    # 更新 turn_index
    conn.execute(
        """UPDATE turns SET turn_index = (
               SELECT COUNT(*) - 1 FROM turns t2 WHERE t2.session_id = turns.session_id AND t2.id <= turns.id
           ) WHERE id = ?""",
        (turn_id,),
    )

    # 更新 session 的 current_turn_id
    conn.execute("UPDATE sessions SET current_turn_id = ? WHERE id = ?", (turn_id, session_id))
    conn.commit()
    conn.close()
    return turn_id


def get_current_turn_id(session_id, db_path=None):
    """获取会话当前回合 ID"""
    conn = get_connection(db_path)
    row = conn.execute("SELECT current_turn_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
    conn.close()
    return row["current_turn_id"] if row else None


def update_turn_response(turn_id, assistant_response, thinking_content, db_path=None):
    """Stop 事件后更新回合的助手回复和思考过程"""
    conn = get_connection(db_path)
    conn.execute(
        """UPDATE turns SET assistant_response = ?, thinking_content = ? WHERE id = ?""",
        (assistant_response, thinking_content, turn_id),
    )
    conn.commit()
    conn.close()


def get_turns(session_id, db_path=None):
    """获取会话所有对话回合"""
    conn = get_connection(db_path)
    rows = conn.execute(
        "SELECT * FROM turns WHERE session_id = ? ORDER BY turn_index",
        (session_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_turn(turn_id, db_path=None):
    """获取单个回合"""
    conn = get_connection(db_path)
    row = conn.execute("SELECT * FROM turns WHERE id = ?", (turn_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# ─── ToolCall 操作 ────────────────────────────────────────────

def record_tool_call(session_id, turn_id, tool_name, tool_input, tool_response, duration_ms, success=True, db_path=None):
    """记录工具调用"""
    conn = get_connection(db_path)
    conn.execute(
        """INSERT INTO tool_calls (session_id, turn_id, tool_name, tool_input, tool_response, duration_ms, timestamp, success)
           VALUES (?, ?, ?, ?, ?, ?, datetime('now'), ?)""",
        (session_id, turn_id, tool_name,
         json.dumps(tool_input, ensure_ascii=False) if isinstance(tool_input, dict) else str(tool_input),
         json.dumps(tool_response, ensure_ascii=False) if isinstance(tool_response, dict) else str(tool_response),
         duration_ms, 1 if success else 0),
    )
    conn.commit()
    conn.close()


def get_tool_calls(session_id=None, turn_id=None, db_path=None):
    """获取工具调用记录，可按 session 或 turn 过滤"""
    conn = get_connection(db_path)
    if turn_id:
        rows = conn.execute(
            "SELECT * FROM tool_calls WHERE turn_id = ? ORDER BY id", (turn_id,)
        ).fetchall()
    elif session_id:
        rows = conn.execute(
            "SELECT * FROM tool_calls WHERE session_id = ? ORDER BY id", (session_id,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM tool_calls ORDER BY id DESC LIMIT 100").fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Transcript 偏移量管理 ────────────────────────────────────

def get_transcript_offset(session_id, db_path=None):
    """获取上次已读到的 transcript 偏移量"""
    conn = get_connection(db_path)
    row = conn.execute("SELECT transcript_offset FROM sessions WHERE id = ?", (session_id,)).fetchone()
    conn.close()
    return row["transcript_offset"] if row else 0


def set_transcript_offset(session_id, offset, db_path=None):
    """更新已读到的 transcript 偏移量"""
    conn = get_connection(db_path)
    conn.execute("UPDATE sessions SET transcript_offset = ? WHERE id = ?", (offset, session_id))
    conn.commit()
    conn.close()


def clear_current_turn(session_id, db_path=None):
    """清除会话当前回合"""
    conn = get_connection(db_path)
    conn.execute("UPDATE sessions SET current_turn_id = NULL WHERE id = ?", (session_id,))
    conn.commit()
    conn.close()
