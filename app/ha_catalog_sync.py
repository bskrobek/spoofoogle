"""Catalog-based voice commands for a shared, read-only HA catalog sync."""
import json,os,threading,time
from functools import lru_cache
from pathlib import Path
from ai_backend_settings import shared_root
from panel_data import atomic_json,read_json
from conversation_end import normalize
from speech_languages import selected

@lru_cache(maxsize=1)
def reply_catalog():
 value=json.loads((Path(__file__).parent/'assets/ha_intents/ha_sync.json').read_text(encoding='utf-8-sig'))
 required={'ready','recent','running','error','idle'}
 if value.get('schema')!=1 or not isinstance(value.get('languages'),dict) or 'en' not in value['languages']:raise ValueError('Invalid synchronization reply catalog')
 for replies in value['languages'].values():
  if not isinstance(replies,dict) or set(replies)!=required or any(not isinstance(text,str) or not text.strip() or len(text)>500 for text in replies.values()):raise ValueError('Invalid synchronization replies')
 return value['languages']

def message(root,state):
 catalog=reply_catalog();replies=catalog.get(selected(root),catalog['en'])
 return replies.get(state,replies['error'])

SYNC_BUDGET_SECONDS=30
VOICE_WAIT_SECONDS=1.5
COOLDOWN_SECONDS=10
_windows_lock=threading.Lock()
from local_voice_commands import for_root as command_profile

def _status_path(root):return shared_root(root).parent/'runtime/ha_catalog_sync.json'

def status(root):
 value=read_json(_status_path(root),{'state':'idle'})
 if value.get('state')=='running' and time.time()-value.get('started',0)>SYNC_BUDGET_SECONDS+5:
  return {**value,'state':'error','error_type':'InterruptedSync'}
 return value

def _acquire(root):
 path=_status_path(root).with_suffix('.lock');path.parent.mkdir(parents=True,exist_ok=True)
 if os.name=='nt':
  if not _windows_lock.acquire(blocking=False):return None
  return _windows_lock
 import fcntl
 lock=path.open('a')
 try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:lock.close();return None
 return lock

def _release(lock):
 if os.name=='nt':lock.release();return
 import fcntl
 try:fcntl.flock(lock,fcntl.LOCK_UN)
 finally:lock.close()

def request_sync(root,wait=VOICE_WAIT_SECONDS):
 root=Path(root);lock=_acquire(root)
 if lock is None:return {**status(root),'state':'running'}
 previous=status(root)
 if previous.get('state')=='ready' and 0<=time.time()-previous.get('finished',0)<COOLDOWN_SECONDS:
  _release(lock);return {**previous,'state':'recent'}
 started=time.time();done=threading.Event()
 try:atomic_json(_status_path(root),{'state':'running','started':started,'updated':started})
 except Exception:_release(lock);raise
 def work():
  try:
   from ha_entity_catalog import refresh
   result=refresh(root=root,deadline=time.monotonic()+SYNC_BUDGET_SECONDS)
   atomic_json(_status_path(root),{'state':'ready','started':started,'updated':time.time(),'finished':time.time(),'count':result['count'],'seconds':round(time.time()-started,3)})
  except Exception as error:
   atomic_json(_status_path(root),{'state':'error','started':started,'updated':time.time(),'finished':time.time(),'error_type':type(error).__name__})
  finally:_release(lock);done.set()
 try:threading.Thread(target=work,name='ha-catalog-sync',daemon=True).start()
 except Exception:
  _release(lock);atomic_json(_status_path(root),{'state':'error','started':started,'updated':time.time(),'error_type':'WorkerStartError'});raise
 done.wait(max(0,min(wait,VOICE_WAIT_SECONDS)))
 return status(root)

def handle(question,root):
 text=normalize(question)
 current=command_profile(root)
 if text in {normalize(p) for p in current['phrases']['ha_sync']}:
  from voice_agent_budget import check_cancelled
  check_cancelled()
  try:value=request_sync(root)
  except Exception:value={'state':'error'}
 elif text in {normalize(p) for p in current['phrases']['ha_sync_status']}:value=status(root)
 else:return None
 return message(root,value.get('state','error'))
