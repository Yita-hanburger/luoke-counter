from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import sqlite3
import os

app = Flask(__name__)
CORS(app)

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'luoke.db')


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT DEFAULT (datetime('now', 'localtime')),
            updated_at TEXT DEFAULT (datetime('now', 'localtime'))
        );
        CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            spirit_name TEXT NOT NULL COLLATE NOCASE,
            quantity INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'polluted',
            created_at TEXT DEFAULT (datetime('now', 'localtime')),
            updated_at TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE,
            UNIQUE(task_id, spirit_name, status)
        );
        CREATE INDEX IF NOT EXISTS idx_entries_task ON entries(task_id);
    ''')
    conn.commit()
    conn.close()


init_db()


# ========== Static files ==========

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


# ========== Task APIs ==========

@app.route('/api/tasks', methods=['GET'])
def list_tasks():
    task_id = request.args.get('id')
    status_filter = request.args.get('status', 'all')
    conn = get_db()

    # Return single task if id is specified
    if task_id is not None:
        task = conn.execute('SELECT * FROM tasks WHERE id = ?', (task_id,)).fetchone()
        conn.close()
        if not task:
            return jsonify({'error': '任务不存在'}), 404
        return jsonify(dict(task))

    # Return list filtered by status
    if status_filter == 'all':
        tasks = conn.execute('SELECT * FROM tasks ORDER BY created_at DESC').fetchall()
    else:
        tasks = conn.execute(
            'SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC',
            (status_filter,)
        ).fetchall()
    conn.close()
    return jsonify([dict(t) for t in tasks])


@app.route('/api/tasks', methods=['POST'])
def create_task():
    data = request.get_json(force=True)
    if not data:
        return jsonify({'error': '请求体为空'}), 400
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': '任务名称不能为空'}), 400
    conn = get_db()
    cur = conn.execute('INSERT INTO tasks (name) VALUES (?)', (name,))
    conn.commit()
    task = conn.execute('SELECT * FROM tasks WHERE id = ?', (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(task)), 201


@app.route('/api/tasks/<int:task_id>', methods=['PUT'])
def update_task(task_id):
    data = request.get_json(force=True)
    if not data:
        return jsonify({'error': '请求体为空'}), 400
    conn = get_db()
    task = conn.execute('SELECT * FROM tasks WHERE id = ?', (task_id,)).fetchone()
    if not task:
        conn.close()
        return jsonify({'error': '任务不存在'}), 404

    if 'status' in data:
        conn.execute(
            'UPDATE tasks SET status = ?, updated_at = datetime("now", "localtime") WHERE id = ?',
            (data['status'], task_id)
        )
    if 'name' in data:
        name = data['name'].strip()
        if name:
            conn.execute(
                'UPDATE tasks SET name = ?, updated_at = datetime("now", "localtime") WHERE id = ?',
                (name, task_id)
            )
    conn.commit()
    task = conn.execute('SELECT * FROM tasks WHERE id = ?', (task_id,)).fetchone()
    conn.close()
    return jsonify(dict(task))


@app.route('/api/tasks/<int:task_id>', methods=['DELETE'])
def delete_task(task_id):
    conn = get_db()
    conn.execute('DELETE FROM entries WHERE task_id = ?', (task_id,))
    conn.execute('DELETE FROM tasks WHERE id = ?', (task_id,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


# ========== Entry APIs ==========

@app.route('/api/tasks/<int:task_id>/entries', methods=['GET'])
def list_entries(task_id):
    conn = get_db()
    entries = conn.execute(
        'SELECT * FROM entries WHERE task_id = ? ORDER BY status DESC, quantity DESC, spirit_name',
        (task_id,)
    ).fetchall()
    conn.close()
    return jsonify([dict(e) for e in entries])


@app.route('/api/tasks/<int:task_id>/entries', methods=['POST'])
def add_entry(task_id):
    data = request.get_json(force=True)
    if not data:
        return jsonify({'error': '请求体为空'}), 400
    spirit_name = data.get('spirit_name', '').strip()
    quantity = data.get('quantity', 1)
    status = data.get('status', 'polluted')

    if not spirit_name:
        return jsonify({'error': '精灵名称不能为空'}), 400
    if quantity < 1:
        return jsonify({'error': '数量至少为1'}), 400
    if status not in ('polluted', 'shiny'):
        return jsonify({'error': '状态无效'}), 400

    conn = get_db()

    task = conn.execute('SELECT * FROM tasks WHERE id = ?', (task_id,)).fetchone()
    if not task:
        conn.close()
        return jsonify({'error': '任务不存在'}), 404
    if task['status'] != 'active':
        conn.close()
        return jsonify({'error': '任务已结束，无法添加记录'}), 400

    existing = conn.execute(
        'SELECT * FROM entries WHERE task_id = ? AND spirit_name = ? AND status = ?',
        (task_id, spirit_name, status)
    ).fetchone()

    if existing:
        conn.execute(
            'UPDATE entries SET quantity = quantity + ?, updated_at = datetime("now", "localtime") WHERE id = ?',
            (quantity, existing['id'])
        )
    else:
        conn.execute(
            'INSERT INTO entries (task_id, spirit_name, quantity, status) VALUES (?, ?, ?, ?)',
            (task_id, spirit_name, quantity, status)
        )

    conn.commit()
    entries = conn.execute(
        'SELECT * FROM entries WHERE task_id = ? ORDER BY status DESC, quantity DESC, spirit_name',
        (task_id,)
    ).fetchall()
    conn.close()
    return jsonify([dict(e) for e in entries]), 201


@app.route('/api/entries/<int:entry_id>', methods=['PUT'])
def update_entry(entry_id):
    data = request.get_json(force=True)
    if not data:
        return jsonify({'error': '请求体为空'}), 400
    conn = get_db()
    entry = conn.execute('SELECT * FROM entries WHERE id = ?', (entry_id,)).fetchone()
    if not entry:
        conn.close()
        return jsonify({'error': '记录不存在'}), 404

    task = conn.execute('SELECT * FROM tasks WHERE id = ?', (entry['task_id'],)).fetchone()
    if task and task['status'] != 'active':
        conn.close()
        return jsonify({'error': '任务已结束，无法修改'}), 400

    if 'quantity' in data:
        qty = data['quantity']
        if qty < 0:
            conn.close()
            return jsonify({'error': '数量不能为负数'}), 400
        if qty == 0:
            conn.execute('DELETE FROM entries WHERE id = ?', (entry_id,))
            conn.commit()
            conn.close()
            return jsonify({'ok': True, 'deleted': True})
        conn.execute(
            'UPDATE entries SET quantity = ?, updated_at = datetime("now", "localtime") WHERE id = ?',
            (qty, entry_id)
        )
    conn.commit()
    updated = conn.execute('SELECT * FROM entries WHERE id = ?', (entry_id,)).fetchone()
    conn.close()
    return jsonify(dict(updated) if updated else {'ok': True, 'deleted': True})


@app.route('/api/entries/<int:entry_id>', methods=['DELETE'])
def delete_entry(entry_id):
    conn = get_db()
    entry = conn.execute('SELECT * FROM entries WHERE id = ?', (entry_id,)).fetchone()
    if entry:
        task = conn.execute('SELECT * FROM tasks WHERE id = ?', (entry['task_id'],)).fetchone()
        if task and task['status'] != 'active':
            conn.close()
            return jsonify({'error': '任务已结束，无法删除'}), 400
        conn.execute('DELETE FROM entries WHERE id = ?', (entry_id,))
        conn.commit()
    conn.close()
    return jsonify({'ok': True})


# ========== Shiny stats APIs ==========

@app.route('/api/shinies', methods=['GET'])
def list_shinies():
    conn = get_db()
    rows = conn.execute('''
        SELECT e.*, t.name AS task_name
        FROM entries e
        JOIN tasks t ON t.id = e.task_id
        WHERE e.status = 'shiny' AND t.status = 'completed'
        ORDER BY e.created_at DESC
    ''').fetchall()

    result = []
    for r in rows:
        entry = dict(r)
        total_polluted = conn.execute(
            'SELECT COALESCE(SUM(quantity), 0) AS total FROM entries WHERE task_id = ? AND status = \'polluted\'',
            (r['task_id'],)
        ).fetchone()['total']
        entry['total_polluted'] = total_polluted
        result.append(entry)
    conn.close()
    return jsonify(result)


@app.route('/api/shinies/<int:entry_id>', methods=['GET'])
def shiny_detail(entry_id):
    conn = get_db()
    entry = conn.execute('''
        SELECT e.*, t.name AS task_name
        FROM entries e
        JOIN tasks t ON t.id = e.task_id
        WHERE e.id = ? AND e.status = 'shiny'
    ''', (entry_id,)).fetchone()

    if not entry:
        conn.close()
        return jsonify({'error': '记录不存在'}), 404

    task_entries = conn.execute(
        'SELECT * FROM entries WHERE task_id = ? ORDER BY status DESC, quantity DESC, spirit_name',
        (entry['task_id'],)
    ).fetchall()

    total_polluted = sum(e['quantity'] for e in task_entries if e['status'] == 'polluted')
    conn.close()
    return jsonify({
        'shiny': dict(entry),
        'task_entries': [dict(e) for e in task_entries],
        'total_polluted': total_polluted
    })


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5123))
    print(f'洛克王国异色污染计数 - 服务器已启动')
    print(f'本地访问: http://127.0.0.1:{port}')
    try:
        import socket
        hostname = socket.gethostname()
        local_ip = socket.gethostbyname(hostname)
        print(f'局域网访问: http://{local_ip}:{port}')
    except:
        pass
    print('按 Ctrl+C 停止服务器')
    app.run(host='0.0.0.0', port=port, debug=False)
