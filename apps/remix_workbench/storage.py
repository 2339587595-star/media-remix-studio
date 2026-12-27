import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from config import DATA

LOCK = threading.RLock()
DB = DATA / 'workbench.sqlite'

def now():
    return datetime.now(timezone.utc).isoformat()

def uid(prefix):
    return prefix+'_'+uuid.uuid4().hex[:16]

def connection():
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    return con

def initialize():
    with connection() as con:
        con.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, current_version TEXT, payload TEXT);
        CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, project_id TEXT, parent_id TEXT, label TEXT, created TEXT, status TEXT, preview TEXT, snapshot TEXT, changes TEXT, native TEXT);
        CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, kind TEXT, name TEXT, payload TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, project_id TEXT, version_id TEXT, role TEXT, status TEXT, phase TEXT, created TEXT, updated TEXT, prompt TEXT, result TEXT, thread_id TEXT, error TEXT, payload TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        ''')

def query(sql, args=()):
    with LOCK, connection() as con:
        return [dict(r) for r in con.execute(sql, args)]

def execute(sql, args=()):
    with LOCK, connection() as con:
        con.execute(sql, args)

def dumps(value):
    return json.dumps(value, ensure_ascii=False)

def load(row, *fields):
    row = dict(row)
    for f in fields:
        if row.get(f):
            row[f] = json.loads(row[f])
    return row

def version(version_id):
    rows = query('SELECT * FROM versions WHERE id=?', (version_id,))
    if not rows:
        raise ValueError('版本不存在')
    return load(rows[0], 'snapshot', 'changes', 'native')

def asset(asset_id):
    rows = query('SELECT * FROM assets WHERE id=?', (asset_id,))
    if not rows:
        raise ValueError('素材不存在')
    return load(rows[0], 'payload')

def register(kind, name, payload, asset_id=None):
    asset_id = asset_id or uid('asset')
    execute('INSERT OR IGNORE INTO assets VALUES(?,?,?,?)', (asset_id, kind, name, dumps(payload)))
    return asset_id

def task_update(task_id, **fields):
    fields['updated'] = now()
    if 'payload' in fields:
        fields['payload'] = dumps(fields['payload'])
    execute('UPDATE tasks SET '+','.join(k+'=?' for k in fields)+' WHERE id=?', tuple(fields.values())+(task_id,))
