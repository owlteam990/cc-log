#!/usr/bin/env python3
"""插入演示数据到数据库"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from db.database import (init_db, create_session, create_turn,
    update_turn_response, record_tool_call, end_session, get_connection)

# 清理
conn = get_connection()
conn.execute('DELETE FROM tool_calls')
conn.execute('DELETE FROM turns')
conn.execute('DELETE FROM sessions')
conn.commit()
conn.close()

# === 演示会话 1 ===
sid = 'demo-001'
create_session(sid, '/Volumes/PRODSSD/ai/cc-log', 'claude-sonnet-4-6', 'startup', '/tmp/demo.jsonl')

t1 = create_turn(sid, '帮我写一个 Python 快速排序')
record_tool_call(sid, t1, 'Write', {'file_path': 'quicksort.py', 'content': 'def quicksort(arr):...'}, {'success': True}, 12)
update_turn_response(t1,
    '以下是快速排序的实现...\n\n```python\ndef quicksort(arr):\n    if len(arr) <= 1:\n        return arr\n    pivot = arr[0]\n    less = [x for x in arr[1:] if x <= pivot]\n    more = [x for x in arr[1:] if x > pivot]\n    return quicksort(less) + [pivot] + quicksort(more)\n```\n\n这个实现使用列表推导式来分区，时间复杂度 O(n log n)，但在最坏情况下（已排序数组）会退化到 O(n^2)。',
    '用户要求写快速排序。Python 内置的 sorted() 使用 Timsort，通常比手写快排更高效。但作为教学示例，我会给出一个清晰的实现。我会用列表推导式来简化分区逻辑，但需要注意这不是原地排序。')

t2 = create_turn(sid, '这个排序有什么问题？')
update_turn_response(t2,
    '这个实现有以下几个问题：\n\n1. **空间效率低**：使用了额外的列表 less 和 more，不是原地排序\n2. **最坏情况 O(n^2)**：当选取第一个元素作为 pivot，遇到已排序数组时\n\n改进方案：使用随机 pivot，或者三数取中法。',
    '用户问排序的问题。我需要指出空间复杂度和时间复杂度方面的问题。不是原地排序意味着额外 O(n) 空间。最坏情况发生在已排序或逆序输入。')

end_session(sid)

# === 演示会话 2 ===
sid2 = 'demo-002'
create_session(sid2, '/Volumes/PRODSSD/project/demo', 'claude-opus-4-7', 'startup', '/tmp/demo2.jsonl')

t3 = create_turn(sid2, '帮我设计一个用户认证系统的数据库表结构')
record_tool_call(sid2, t3, 'Write', {'file_path': 'schema.sql', 'content': 'CREATE TABLE users (id, username, password_hash, email, created_at)...'}, {'success': True}, 20)
record_tool_call(sid2, t3, 'Bash', {'command': 'sqlite3 test.db < schema.sql'}, {'stdout': ''}, 150)
update_turn_response(t3,
    '已创建用户认证数据库 schema，包含以下表：\n\n- `users` — 用户基础信息（id, username, password_hash, email）\n- `roles` — 角色定义\n- `permissions` — 权限定义\n- `user_roles` — 用户-角色关联\n- `role_permissions` — 角色-权限关联\n\n支持 RBAC 权限模型，可通过角色灵活分配权限。',
    '用户要设计认证系统。标准做法是用 RBAC 模型，需要 5 张表：users 存账号密码，roles/permissions 存角色和权限定义，两张关联表实现多对多关系。密码要用 bcrypt 哈希。')

print('Demo data inserted: 2 sessions, 3 turns')
