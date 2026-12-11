"""Explicit, reversible pause of speaker interception for Google Home provisioning."""
import time,threading
from pathlib import Path
from panel_data import atomic_json,read_json
from device_onboarding import profiles,storage,key_for,profile_path,manager_ready,request
_LOCK=threading.RLock()
BUSY={'active','starting','restarting','queued','testing','stopping'}

def path(root):return Path(root).parent/'runtime/google_home_pause.json'
def paused(root):return read_json(path(root),{}).get('enabled') is True

def status(root,services=None):
 from panel_data import services as service_states
 from speaker_setup import alive,TERMINAL
 known=profiles(root);active=[p['key'] for p in known.values() if p.get('state') in BUSY]
 manager=read_json(Path(root).parent/'runtime/device_manager.json',{})
 jobs=[]
 for entry in storage(root,'speaker_setup').glob('*/state.json'):
  value=read_json(entry,{})
  if value.get('phase') not in TERMINAL and value and (alive(value) or time.time()-value.get('updated',0)<20):jobs.append(entry.parent.name)
 service=services if services is not None else service_states()
 legacy=any(service.get(unit,{}).get('state') in ('active','activating','deactivating') for unit in ('mini-voice.service','mini-network.service'))
 network=[]
 for entry in storage(root,'device_tests').glob('*.network.json'):
  value=read_json(entry,{})
  if value.get('running') is True:network.append(entry.stem)
 active_workers=list(manager.get('active_keys',[])) if manager.get('running') else []
 return {'paused':paused(root),'safe_for_google_home':not(active or active_workers or jobs or legacy or network),'active_speakers':len(set(active)|set(active_workers)),'setup_jobs':len(jobs),'legacy_active':legacy,'network_workers':len(network)}

def pause(root):
 from speaker_setup import command,TERMINAL
 with _LOCK:
  saved=read_json(path(root),{})
  known=profiles(root)
  if not saved.get('enabled'):
   saved={'enabled':True,'created':time.time(),'previous':[{'id':p['id'],'mac':p.get('mac'),'desired_mode':p.get('desired_mode'),'state':p.get('state')} for p in known.values()]}
   atomic_json(path(root),saved)
  # The supervisor checks this flag before starting or resuming any worker.
  for entry in storage(root,'speaker_setup').glob('*/state.json'):
   job=read_json(entry,{})
   if job and job.get('phase') not in TERMINAL:
    try:command(root,entry.parent.name,job['id'],'cancel')
    except ValueError:pass
  for profile in known.values():
   if profile.get('state') in BUSY:
    if not manager_ready(root):raise ValueError('Uruchom menedżer głośników, aby bezpiecznie zakończyć przechwytywanie ruchu.')
    request('stop_test',profile['id'],root)
   elif profile.get('desired_mode')=='agent':
    profile['desired_mode']=None;atomic_json(profile_path(root,profile['key']),{k:v for k,v in profile.items() if k!='test'})
  from panel_data import services
  current=services()
  if any(current.get(unit,{}).get('state')=='active' for unit in ('mini-voice.service','mini-network.service')):
   from speaker_registry import control
   saved['legacy_was_active']=True;atomic_json(path(root),saved)
   control('primary','disconnect',root)
 return status(root)

def resume(root,restore=True):
 with _LOCK:
  saved=read_json(path(root),{})
  if not saved.get('enabled'):return status(root)
  if not status(root)['safe_for_google_home']:raise ValueError('Trwa zatrzymywanie obsługi. Poczekaj na potwierdzenie zakończenia przechwytywania.')
  saved.update(enabled=False,resumed=time.time());atomic_json(path(root),saved)
  if not restore:return status(root)
  from device_onboarding import transport_verified
  for previous in saved.get('previous',[]):
   if previous.get('desired_mode')!='agent':continue
   key=key_for(previous['id']);target=profile_path(root,key);profile=read_json(target,{})
   if profile.get('id')!=previous['id'] or profile.get('mac')!=previous.get('mac') or not transport_verified(profile,root):continue
   profile.update(desired_mode='agent',state='checked');atomic_json(target,profile)
  if saved.get('legacy_was_active'):
   from speaker_registry import control
   control('primary','connect',root)
 return status(root)
