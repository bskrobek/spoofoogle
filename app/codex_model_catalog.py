"""Read available subscription models via Codex's private app-server protocol."""
import json
import queue
import subprocess
import threading
import time

_lock=threading.Lock()
_cache=None
_expires=0

def available_models():
    global _cache,_expires
    with _lock:
        if _cache is not None and time.monotonic()<_expires:return _cache
        from codex_backend import executable
        from codex_auth import environment
        process=subprocess.Popen([executable(),'app-server','--stdio','-c','forced_login_method="chatgpt"'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=environment())
        messages=queue.Queue()
        def read():
            try:
                for line in process.stdout:
                    if len(line)>1_000_000:continue
                    try:messages.put(json.loads(line))
                    except ValueError:pass
            finally:messages.put(None)
        threading.Thread(target=read,daemon=True).start()
        def send(value):
            process.stdin.write((json.dumps(value)+'\n').encode());process.stdin.flush()
        def rpc(identifier,method,params):
            send({'id':identifier,'method':method,'params':params})
            deadline=time.monotonic()+15
            while True:
                message=messages.get(timeout=max(.01,deadline-time.monotonic()))
                if message is None:raise ValueError('Codex zakończył odczyt modeli. Sprawdź logowanie.')
                if message.get('id')==identifier:
                    if 'error' in message:raise ValueError('Codex nie udostępnił listy modeli. Sprawdź logowanie.')
                    return message.get('result',{})
        try:
            rpc(1,'initialize',{'clientInfo':{'name':'spoofoogle_model_catalog','version':'1'}})
            send({'method':'initialized','params':{}})
            models=[];cursor=None
            for page in range(10):
                result=rpc(page+2,'model/list',{'limit':100,**({'cursor':cursor} if cursor else {})})
                for item in result.get('data',[]):
                    model=item.get('model') or item.get('id')
                    if not isinstance(model,str) or not model:continue
                    models.append({'id':model,'name':item.get('displayName') or model,'default':bool(item.get('isDefault')),'efforts':[v['reasoningEffort'] for v in item.get('supportedReasoningEfforts',[]) if isinstance(v,dict) and isinstance(v.get('reasoningEffort'),str)]})
                cursor=result.get('nextCursor')
                if not cursor:break
            if not models:raise ValueError('Codex zwrócił pustą listę modeli. Sprawdź logowanie.')
            _cache={'models':models};_expires=time.monotonic()+60
            return _cache
        except (queue.Empty,OSError):
            raise ValueError('Nie udało się pobrać modeli Codexa. Spróbuj ponownie.') from None
        finally:
            if process.poll() is None:
                process.terminate()
                try:process.wait(timeout=3)
                except subprocess.TimeoutExpired:process.kill();process.wait()
            for stream in (process.stdin,process.stdout):
                if stream:stream.close()
