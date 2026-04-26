"""
Flask Web UI — 查看 Claude Code 会话记录、对话内容和思考过程
"""

import sys
import os
import json

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from flask import Flask, render_template, request, jsonify, g
from db.database import (
    list_sessions, get_session, get_turns, get_turn,
    get_tool_calls, DEFAULT_DB_PATH, get_connection,
)

app = Flask(__name__)


@app.route("/")
def index():
    """会话列表页"""
    page = request.args.get("page", 1, type=int)
    per_page = 30
    offset = (page - 1) * per_page
    sessions = list_sessions(limit=per_page, offset=offset)
    return render_template("index.html", sessions=sessions, page=page)


@app.route("/session/<session_id>")
def session_detail(session_id):
    """会话详情页 — 查看完整对话、思考过程、工具调用"""
    session = get_session(session_id)
    if not session:
        return render_template("404.html"), 404

    turns = get_turns(session_id)

    # 为每个 turn 关联工具调用
    enriched_turns = []
    for turn in turns:
        turn_dict = dict(turn)
        turn_dict["tool_calls"] = get_tool_calls(turn_id=turn["id"])
        enriched_turns.append(turn_dict)

    return render_template("session.html", session=session, turns=enriched_turns)


@app.route("/api/session/<session_id>")
def api_session(session_id):
    """API: 获取会话详情"""
    session = get_session(session_id)
    if not session:
        return jsonify({"error": "not found"}), 404

    turns = get_turns(session_id)
    enriched = []
    for turn in turns:
        t = dict(turn)
        t["tool_calls"] = get_tool_calls(turn_id=turn["id"])
        enriched.append(t)

    return jsonify({"session": session, "turns": enriched})


@app.route("/api/sessions")
def api_sessions():
    """API: 列出最近会话"""
    limit = request.args.get("limit", 50, type=int)
    offset = request.args.get("offset", 0, type=int)
    sessions = list_sessions(limit=limit, offset=offset)
    return jsonify(sessions)


@app.route("/api/stats")
def api_stats():
    """API: 统计信息"""
    conn = get_connection()
    total_sessions = conn.execute("SELECT COUNT(*) as c FROM sessions").fetchone()["c"]
    total_turns = conn.execute("SELECT COUNT(*) as c FROM turns").fetchone()["c"]
    total_tool_calls = conn.execute("SELECT COUNT(*) as c FROM tool_calls").fetchone()["c"]
    active_sessions = conn.execute(
        "SELECT COUNT(*) as c FROM sessions WHERE status = 'active'"
    ).fetchone()["c"]

    # 带思考的回合数
    thinking_turns = conn.execute(
        "SELECT COUNT(*) as c FROM turns WHERE thinking_content IS NOT NULL AND thinking_content != ''"
    ).fetchone()["c"]

    conn.close()
    return jsonify({
        "total_sessions": total_sessions,
        "active_sessions": active_sessions,
        "total_turns": total_turns,
        "thinking_turns": thinking_turns,
        "total_tool_calls": total_tool_calls,
    })


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
