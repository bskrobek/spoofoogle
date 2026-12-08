"""Private pipe bridge to a per-device, unprivileged agent process."""
import base64,json,os,queue,signal,subprocess,sys,threading,time
from pathlib import Path
from device_agent_environment import prepare
from voice_agent_budget import VoiceTurnCancelled

class Agent:
 def __init__(self,profile,root,verification=False):
  self.app=prepare(profile,root,namespace='device_checks' if verification else 'device_agents');self.lock=threading.Lock();self.write_lock=threading.Lock();self.messages=queue.Queue();self.closed=False;self.serial=0
  environment=os.environ.copy();environment.update(MINI_PIPER_NO_SPIN='1',OMP_NUM_THREADS='2',OMP_WAIT_POLICY='PASSIVE')
  self.process=subprocess.Popen([sys.executable,'-u','-B',str(Path(root)/'device_agent_process.py'),'--app',str(self.app)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=environment,start_new_session=True)
  def read():
   try:
    for line in self.process.stdout:
     if len(line)>1000000:raise ValueError('Oversized agent IPC response')
     self.messages.put(json.loads(line))
   finally:self.messages.put({'type':'closed'})
  threading.Thread(target=read,name='device-agent-pipe',daemon=True).start()
  try:
   if self.messages.get(timeout=60).get('type')!='ready':raise RuntimeError('Agent failed to initialize')
  except Exception:self.close();raise
 def _send(self,value):
  with self.write_lock:
   self.process.stdin.write(json.dumps(value).encode()+b'\n');self.process.stdin.flush()
 def callback(self,request,output,stream,sequence,continuation=False):
  with self.lock:
   if self.closed:raise RuntimeError('Agent closed')
   def cancelled():
    check=getattr(output,'cancelled',None)
    return callable(check) and check() is True
   if cancelled():raise VoiceTurnCancelled()
   self.serial+=1;request_id=self.serial
   diagnostics=getattr(output,'endpoint_diagnostics',None)
   self._send({'type':'request','request_id':request_id,'data':base64.b64encode(request).decode(),'stream':stream,'sequence':sequence,'continuation':continuation,'capture_seconds':getattr(output,'capture_seconds',None),'capture_ended_at':getattr(output,'capture_ended_at',None),'acoustic_context':getattr(output,'acoustic_context',None) if isinstance(getattr(output,'acoustic_context',None),dict) else None,'endpoint_diagnostics':diagnostics if isinstance(diagnostics,dict) else {},'arbitration_context':getattr(output,'arbitration_context',None) if isinstance(getattr(output,'arbitration_context',None),dict) else None})
   deadline=time.monotonic()+90;cancel_at=None
   while True:
    if cancelled() and cancel_at is None:
     self._send({'type':'cancel','request_id':request_id});cancel_at=time.monotonic()
    if cancel_at is not None and time.monotonic()-cancel_at>=3:raise VoiceTurnCancelled()
    if time.monotonic()>=deadline:raise TimeoutError('Device agent turn timed out')
    try:message=self.messages.get(timeout=min(.05,max(.01,deadline-time.monotonic())))
    except queue.Empty:continue
    kind=message.get('type')
    if kind=='closed':raise RuntimeError('Device agent pipe closed')
    if message.get('request_id')!=request_id:continue
    if cancel_at is not None:
     if kind in ('complete','error'):raise VoiceTurnCancelled()
     continue
    if kind=='frame':
     try:output.sendall(base64.b64decode(message['data'],validate=True))
     except (ConnectionError,VoiceTurnCancelled):
      if not cancelled():raise
      self._send({'type':'cancel','request_id':request_id});cancel_at=time.monotonic()
    elif kind=='end_conversation':output.end_conversation()
    elif kind=='complete':return
    elif kind=='error' and message.get('error_type')=='VoiceTurnCancelled':raise VoiceTurnCancelled()
    else:raise RuntimeError('Device agent processing failed')
 def continuation(self,*args):return self.callback(*args,continuation=True)
 def close(self):
  self.closed=True
  if self.process.poll() is None:
   try:self._send({'type':'close'});self.process.wait(timeout=8)
   except (OSError,subprocess.TimeoutExpired):
    try:os.killpg(self.process.pid,signal.SIGTERM)
    except ProcessLookupError:pass
   try:self.process.wait(timeout=5)
   except subprocess.TimeoutExpired:
    os.killpg(self.process.pid,signal.SIGKILL);self.process.wait()
  # Includes an app-server still warming in a daemon thread at interpreter exit.
  try:os.killpg(self.process.pid,signal.SIGTERM)
  except ProcessLookupError:pass
