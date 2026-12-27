import json
import os
import queue
import subprocess
import threading
import time
from config import CODEX, CHATCUT, CODEX_MODEL, CODEX_EFFORT, CODEX_LOCKED

MODEL_CATALOG=[]

def model_selection(value=None):
    value=value or {}
    model=CODEX_MODEL if CODEX_LOCKED else value.get('model') or CODEX_MODEL
    effort=CODEX_EFFORT if CODEX_LOCKED else value.get('effort') or CODEX_EFFORT
    if not isinstance(model,str) or not model.startswith('gpt-') or any(c in model for c in '\r\n\"'):
        raise ValueError('模型名称无效')
    if effort not in ('low','medium','high','xhigh','max','ultra'):raise ValueError('思考档位无效')
    return {'model':model,'effort':effort}

def codex_model_params(selection=None):
    choice=model_selection(selection)
    return {'model':choice['model'],'config':{'model_reasoning_effort':choice['effort']}}

def pinned_codex_params(method, params, policy=None):
    """Bind each independent job to its submitted choice, including resumed chats."""
    choice=model_selection(policy)
    value=dict(params)
    if method in ('thread/start','thread/resume','thread/fork'):
        value['model']=choice['model']
        value['config']={**(value.get('config') or {}),'model_reasoning_effort':choice['effort']}
    elif method=='turn/start':
        value.update(**choice)
        if value.get('collaborationMode'):
            mode=dict(value['collaborationMode'])
            mode['settings']={**mode.get('settings',{}),'model':choice['model'],'reasoning_effort':choice['effort']}
            value['collaborationMode']=mode
    return value

class Rpc:
    def __init__(self, command, protocol='codex', model_policy=None):
        self.protocol = protocol
        self.model_policy=model_selection(model_policy)
        self.seq = 0
        self.events = queue.Queue()
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._reader, daemon=True).start()
        if protocol == 'mcp':
            self.request('initialize', {'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'remix-workbench','version':'0.1.0'}}, timeout=30)
            self.send({'jsonrpc':'2.0','method':'notifications/initialized'})
        else:
            self.request('initialize', {'clientInfo':{'name':'remix_workbench','title':'影视二创工作台','version':'0.1.0'}}, timeout=30)
            self.send({'method':'initialized','params':{}})

    def _reader(self):
        for line in self.proc.stdout:
            try:
                self.events.put(json.loads(line))
            except ValueError:
                pass
        self.events.put({'_closed':True})

    def send(self, value):
        if self.protocol=='codex' and value.get('method') in ('thread/start','thread/resume','thread/fork','turn/start'):
            value={**value,'params':pinned_codex_params(value['method'],value.get('params',{}),self.model_policy)}
        self.proc.stdin.write(json.dumps(value, ensure_ascii=False)+'\n')
        self.proc.stdin.flush()

    def request(self, method, params, timeout=60, on_event=None):
        self.seq += 1
        ident = self.seq
        msg = {'id':ident,'method':method,'params':params}
        if self.protocol == 'mcp':
            msg['jsonrpc']='2.0'
        self.send(msg)
        deadline = time.monotonic()+timeout
        while time.monotonic()<deadline:
            try:
                event = self.events.get(timeout=max(.01,deadline-time.monotonic()))
            except queue.Empty:
                raise TimeoutError(method+' 超时，本次任务未完成') from None
            if event.get('_closed'):
                raise RuntimeError('本地执行进程已关闭')
            if event.get('id') == ident:
                if 'error' in event:
                    raise RuntimeError(str(event['error'].get('message','接口错误'))[:1200])
                return event.get('result',{})
            if on_event:
                on_event(event)
        raise TimeoutError(method+' 超时')

    def tool(self, name, arguments=None, timeout=90):
        result = self.request('tools/call', {'name':name,'arguments':arguments or {}}, timeout)
        if result.get('isError'):
            raise RuntimeError('\n'.join(c.get('text','') for c in result.get('content',[]) if c.get('type')=='text')[:1600])
        if 'structuredContent' in result:
            return result['structuredContent']
        chunks = [c.get('text','') for c in result.get('content',[]) if c.get('type')=='text']
        text = '\n'.join(chunks)
        try:
            return json.loads(text)
        except ValueError:
            return {'text':text}

    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=8)
            except (OSError,subprocess.TimeoutExpired):
                self.proc.terminate()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

def codex(selection=None):
    global MODEL_CATALOG
    choice=model_selection(selection)
    rpc=Rpc(CODEX+['app-server','-c','mcp_servers.chatcut_desktop.enabled=false',
        '-c','model="'+choice['model']+'"','-c','model_reasoning_effort="'+choice['effort']+'"'],model_policy=choice)
    try:
        models=rpc.request('model/list',{'includeHidden':True},timeout=30).get('data',[])
        MODEL_CATALOG=models
        target=next((m for m in models if m.get('model',m.get('id'))==choice['model']),None)
        if not target or choice['effort'] not in [e.get('reasoningEffort') for e in target.get('supportedReasoningEfforts',[])]:
            raise RuntimeError('当前连接不支持所选模型或思考档位；任务停止，不自动换模型')
        return rpc
    except Exception:
        rpc.close()
        raise

def model_catalog():
    if not MODEL_CATALOG:
        with codex():pass
    return [m for m in MODEL_CATALOG if m.get('model','').startswith('gpt-') and m.get('model')!='gpt-reserve']

def chatcut():
    return Rpc([os.environ.get('COMSPEC',r'C:/Windows/System32/cmd.exe'),'/d','/c',str(CHATCUT)],'mcp')
