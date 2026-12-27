"""Reversible project/version management, independent of rendering workers."""
import json
import re
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.parse import urlparse
import storage as db
from config import PORT

MANAGEMENT_PORT = PORT + 2

def initialize():
    db.execute('CREATE TABLE IF NOT EXISTS workspace_trash(kind TEXT, item_id TEXT, deleted_at TEXT, metadata TEXT, PRIMARY KEY(kind,item_id))')

def catalog():
    initialize()
    with closing(db.connection()) as con, con:
        projects = [dict(r) for r in con.execute('''SELECT p.id,p.name,p.current_version,v.status,v.created
            FROM projects p LEFT JOIN versions v ON v.id=p.current_version
            WHERE NOT EXISTS(SELECT 1 FROM workspace_trash t WHERE t.kind='project' AND t.item_id=p.id)
            ORDER BY p.rowid''')]
        trash = [dict(r) for r in con.execute('SELECT * FROM workspace_trash ORDER BY deleted_at DESC')]
    for row in trash: row['metadata'] = json.loads(row['metadata'])
    return {'projects': projects, 'trash': trash, 'deleted_versions': [r['item_id'] for r in trash if r['kind']=='version']}

def suggested_name(character, theme):
    theme = re.split(r'[。！？\n]', str(theme).strip())[0]
    return (str(character).strip()+' · '+(theme[:32] or '新方案'))[:80]

def change(body):
    initialize()
    kind = body.get('kind'); ident = body.get('id'); action = body.get('action')
    if kind not in ('project','version'): raise ValueError('请选择作品或版本')
    table, field = ('projects','name') if kind=='project' else ('versions','label')
    cancelled = []
    with closing(db.connection()) as con, con:
        con.execute('BEGIN IMMEDIATE')
        row = con.execute(f'SELECT * FROM {table} WHERE id=?',(ident,)).fetchone()
        if not row: raise ValueError('作品或版本不存在')
        pid = ident if kind=='project' else row['project_id']
        if action=='rename':
            name = body.get('name','')
            if not isinstance(name,str) or not name.strip() or len(name.strip())>80:
                raise ValueError('名称请填写1至80个字')
            con.execute(f'UPDATE {table} SET {field}=? WHERE id=?',(name.strip(),ident))
        elif action=='delete':
            con.execute('INSERT OR IGNORE INTO workspace_trash VALUES(?,?,?,?)',
                (kind,ident,db.now(),db.dumps({'name':row[field],'project_id':pid})))
            if kind=='version':
                p = con.execute('SELECT current_version,name FROM projects WHERE id=?',(pid,)).fetchone()
                candidates = con.execute("SELECT id FROM versions v WHERE project_id=? AND NOT EXISTS(SELECT 1 FROM workspace_trash t WHERE t.kind='version' AND t.item_id=v.id) ORDER BY created DESC",(pid,)).fetchall()
                if candidates and p['current_version']==ident:
                    con.execute('UPDATE projects SET current_version=? WHERE id=?',(candidates[0]['id'],pid))
                elif not candidates:
                    con.execute('INSERT OR IGNORE INTO workspace_trash VALUES(?,?,?,?)',('project',pid,db.now(),db.dumps({'name':p['name'],'project_id':pid,'last_version':ident})))
            active = con.execute("SELECT id,version_id,payload FROM tasks WHERE project_id=? AND status IN ('queued','running')",(pid,)).fetchall()
            cancelled = [t['id'] for t in active if kind=='project' or t['version_id']==ident or json.loads(t['payload'] or '{}').get('output_version')==ident]
        elif action=='restore':
            tomb = con.execute('SELECT metadata FROM workspace_trash WHERE kind=? AND item_id=?',(kind,ident)).fetchone()
            con.execute('DELETE FROM workspace_trash WHERE kind=? AND item_id=?',(kind,ident))
            if kind=='version':
                hidden_project = con.execute("SELECT 1 FROM workspace_trash WHERE kind='project' AND item_id=?",(pid,)).fetchone()
                con.execute("DELETE FROM workspace_trash WHERE kind='project' AND item_id=?",(pid,))
                if hidden_project:
                    con.execute('UPDATE projects SET current_version=? WHERE id=?',(ident,pid))
            elif tomb:
                last = json.loads(tomb['metadata']).get('last_version')
                if last:
                    con.execute("DELETE FROM workspace_trash WHERE kind='version' AND item_id=?",(last,))
                    con.execute('UPDATE projects SET current_version=? WHERE id=?',(last,pid))
        else: raise ValueError('未知管理操作')
    # Ask the live process to stop only this deleted item's active tasks.
    cancel_errors = []
    for task_id in cancelled:
        try:
            req=Request(f'http://127.0.0.1:{PORT}/api/cancel-task',data=json.dumps({'task_id':task_id}).encode(),headers={'Content-Type':'application/json','X-Workbench':'1'})
            with urlopen(req,timeout=5) as response: response.read()
        except Exception: cancel_errors.append(task_id)
    return {'ok':True,'project_id':pid,'cancel_errors':cancel_errors,**catalog()}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def allowed(self):
        return self.headers.get('Origin','') in ('',f'http://127.0.0.1:{PORT}',f'http://localhost:{PORT}')
    def reply(self,value,status=200):
        data=json.dumps(value,ensure_ascii=False).encode('utf8')
        self.send_response(status)
        if self.allowed() and self.headers.get('Origin'): self.send_header('Access-Control-Allow-Origin',self.headers['Origin'])
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)))
        self.end_headers();self.wfile.write(data)
    def do_OPTIONS(self):
        if not self.allowed(): return self.reply({'error':'仅接受本地工作台提交'},403)
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin',self.headers.get('Origin',''))
        self.send_header('Access-Control-Allow-Headers','Content-Type,X-Workbench')
        self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS');self.end_headers()
    def do_GET(self):
        if not self.allowed(): return self.reply({'error':'仅接受本地工作台提交'},403)
        if urlparse(self.path).path!='/api/manage/catalog': return self.reply({'error':'未知操作'},404)
        self.reply(catalog())
    def do_POST(self):
        if not self.allowed() or self.headers.get('X-Workbench')!='1': return self.reply({'error':'仅接受本地工作台提交'},403)
        if urlparse(self.path).path!='/api/manage/change': return self.reply({'error':'未知操作'},404)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=16384: raise ValueError('请求过大或为空')
            self.reply(change(json.loads(self.rfile.read(size))))
        except Exception as ex: self.reply({'error':str(ex)},400)

def ensure_service():
    import threading
    try: server=ThreadingHTTPServer(('127.0.0.1',MANAGEMENT_PORT),Handler)
    except OSError:
        with urlopen(f'http://127.0.0.1:{MANAGEMENT_PORT}/api/manage/catalog',timeout=3) as response: json.load(response)
        return
    threading.Thread(target=server.serve_forever,daemon=True).start()

if __name__=='__main__':
    initialize()
    ThreadingHTTPServer(('127.0.0.1',MANAGEMENT_PORT),Handler).serve_forever()
