"""Polish and English voice commands for a shared, read-only HA catalog sync."""
import os,threading,time
from pathlib import Path
from ai_backend_settings import shared_root
from panel_data import atomic_json,read_json
from conversation_end import normalize
from speech_languages import selected

EN_MESSAGES={
 "Odświeżyłam listę urządzeń z Home Assistanta.": "I refreshed the Home Assistant device list.",
 "Lista urządzeń została przed chwilą odświeżona.": "The device list was just refreshed.",
 "Odświeżam listę urządzeń z Home Assistanta. To może potrwać chwilę.": "I am refreshing the Home Assistant device list. This may take a moment.",
 "Nie udało się odświeżyć listy urządzeń z Home Assistanta. Spróbuj ponownie później.": "I could not refresh the Home Assistant device list. Please try again later.",
 "Nie uruchomiono jeszcze synchronizacji urządzeń.": "Device synchronization has not been started yet."
}

def message(root,text):
 return EN_MESSAGES[text] if selected(root)=='en' else text

SYNC_BUDGET_SECONDS=30
VOICE_WAIT_SECONDS=1.5
COOLDOWN_SECONDS=10
_windows_lock=threading.Lock()
COMMANDS={
 'pl':('zsynchronizuj urządzenia','synchronizuj urządzenia','odśwież urządzenia','odśwież listę urządzeń','zsynchronizuj encje','zsynchronizuj urządzenia z home assistanta'),
 'en':('sync devices','synchronize devices','refresh devices','refresh device list','sync home assistant devices','refresh home assistant devices')}
STATUS_COMMANDS={
 'pl':('status synchronizacji urządzeń','sprawdź synchronizację urządzeń'),
 'en':('device sync status','check device sync')}
SYNC_PHRASES={normalize(text) for items in COMMANDS.values() for text in items}
STATUS_PHRASES={normalize(text) for items in STATUS_COMMANDS.values() for text in items}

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
 if text in SYNC_PHRASES:
  from voice_agent_budget import check_cancelled
  check_cancelled()
  try:value=request_sync(root)
  except Exception:value={'state':'error'}
 elif text in STATUS_PHRASES:value=status(root)
 else:return None
 keys={
  'ready':'Odświeżyłam listę urządzeń z Home Assistanta.',
  'recent':'Lista urządzeń została przed chwilą odświeżona.',
  'running':'Odświeżam listę urządzeń z Home Assistanta. To może potrwać chwilę.',
  'error':'Nie udało się odświeżyć listy urządzeń z Home Assistanta. Spróbuj ponownie później.',
  'idle':'Nie uruchomiono jeszcze synchronizacji urządzeń.'}
 return message(root,keys.get(value.get('state'),'Nie udało się odświeżyć listy urządzeń z Home Assistanta. Spróbuj ponownie później.'))
