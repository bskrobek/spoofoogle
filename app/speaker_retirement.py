"""Retire one exact, inactive Cast identity without touching another speaker."""
import time
from pathlib import Path
from panel_data import atomic_json,read_json
from device_onboarding import key_for,profile_path,storage
BUSY={'active','starting','restarting','queued','testing','stopping'}

def marker(root,key):
 import re
 if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{16}',key):raise ValueError('Nieprawidłowy profil głośnika.')
 return Path(root).parent/'runtime/speaker_retirements'/(key+'.json')

def retired(root,key):return marker(root,key).exists()

def remove(root,data):
 if not isinstance(data,dict) or set(data)!={'speaker_id','expected_id'}:raise ValueError('Nieprawidłowe żądanie usunięcia profilu.')
 from device_onboarding import _LOCK
 from speaker_setup import alive,TERMINAL
 key=data['speaker_id'];mark=marker(root,key);target=profile_path(root,key)
 with _LOCK:
  profile=read_json(target,{})
  if not profile or profile.get('id')!=data['expected_id'] or key_for(profile['id'])!=key:raise ValueError('Profil zmienił się. Odśwież listę przed usunięciem.')
  if target.is_symlink():raise ValueError('Nie można usunąć profilu będącego dowiązaniem.')
  def check_stopped():
   current=read_json(target,{})
   manager=read_json(Path(root).parent/'runtime/device_manager.json',{})
   setup=read_json(Path(root).parent/'runtime/speaker_setup'/key/'state.json',{})
   busy=setup and setup.get('phase') not in TERMINAL and (alive(setup) or time.time()-setup.get('updated',0)<20)
   if current.get('state') in BUSY or key in manager.get('active_keys',[]) or busy:raise ValueError('Najpierw zakończ przygotowanie i wyłącz obsługę tego głośnika.')
  check_stopped()
  record={'id':profile['id'],'key':key,'retired_at':time.time()}
  atomic_json(mark,record)  # Prevent supervisor recovery while files are archived.
  try:
   check_stopped()
   archive=Path(root).parent/'runtime/retired_speakers'/key/str(time.time_ns());archive.mkdir(parents=True,mode=0o700)
   bindings=read_json(Path(root)/'device_agent_bindings.json',{})
   from local_rooms import locked,_data,_path
   with locked(root):
    rooms=_data(root)
    record.update(profile=read_json(target,{}),binding=bindings.get(profile['id']),local_room_id=rooms['assignments'].get(profile['id']))
    atomic_json(archive/'record.json',record)
    target.replace(archive/'profile.json')
    preferences=Path(root).parent/'runtime/speaker_preferences'/(key+'.json')
    if preferences.is_file() and not preferences.is_symlink():preferences.replace(archive/'preferences.json')
    scan=read_json(Path(root)/'panel_devices.json',{})
    if scan:scan['devices']=[d for d in scan.get('devices',[]) if d.get('id')!=profile['id']];atomic_json(Path(root)/'panel_devices.json',scan)
    rooms['assignments'].pop(profile['id'],None);atomic_json(_path(root),rooms)
    if profile['id'] in bindings:
     bindings.pop(profile['id']);atomic_json(Path(root)/'device_agent_bindings.json',bindings)
   atomic_json(mark,{**record,'archive':str(archive)})
  except Exception:
   # Keep a completed retirement marked even if optional metadata cleanup fails.
   if target.exists():mark.unlink(missing_ok=True)
   raise
 return {'removed':True,'speaker_id':key,'message':'Profil usunięty ze Spoofoogle. Prywatne archiwum zostało zachowane.'}
