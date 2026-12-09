"""Local room identities and display names; HA mapping is explicit and verified."""
import contextlib,hashlib,json,os,re,threading,uuid
from pathlib import Path
from panel_data import atomic_json,read_json
_LOCK=threading.RLock()
def _path(root):return Path(root).parent/'runtime/local_rooms.json'
def _data(root):return read_json(_path(root),{'rooms':[],'assignments':{}})

def room_for(device_id,root):
 value=_data(root);ident=value.get('assignments',{}).get(device_id)
 return next((r for r in value.get('rooms',[]) if r.get('id')==ident),None)

def snapshot(root):
 value=_data(root)
 names={p.stem:read_json(p,{}).get('name') for p in (Path(root).parent/'runtime/speaker_preferences').glob('*.json')}
 revision=hashlib.sha256(json.dumps([value,names],sort_keys=True,ensure_ascii=True).encode()).hexdigest()
 return {**value,'revision':revision}

@contextlib.contextmanager
def locked(root):
 with _LOCK:
  path=_path(root).with_suffix('.lock');path.parent.mkdir(parents=True,exist_ok=True)
  with path.open('a') as lock:
   if os.name!='nt':
    import fcntl;fcntl.flock(lock,fcntl.LOCK_EX)
   try:yield
   finally:
    if os.name!='nt':fcntl.flock(lock,fcntl.LOCK_UN)

def _name(value):
 if not isinstance(value,str) or not 1<=len(value.strip())<=80 or any(ord(c)<32 for c in value):raise ValueError('Podaj nazwę o długości od 1 do 80 znaków.')
 return value.strip()

def save(root,data):
 if not isinstance(data,dict) or set(data)-{'action','expected_revision','room_id','name','speaker_id','ha_area_id'}:raise ValueError('Nieprawidłowe ustawienia lokalnych pokoi.')
 with locked(root):
  current=snapshot(root)
  if data.get('expected_revision')!=current['revision']:raise ValueError('Pokoje lub nazwy zmieniły się. Odśwież panel przed zapisem.')
  value=_data(root);action=data.get('action');room=next((r for r in value['rooms'] if r['id']==data.get('room_id')),None)
  if action in ('create','rename'):
   name=_name(data.get('name'))
   if any(r['name'].casefold()==name.casefold() and (room is None or r['id']!=room['id']) for r in value['rooms']):raise ValueError('Lokalny pokój o tej nazwie już istnieje.')
   if action=='create':
    if len(value['rooms'])>=100:raise ValueError('Osiągnięto limit lokalnych pokoi.')
    value['rooms'].append({'id':uuid.uuid4().hex,'name':name})
   elif room:room['name']=name
   else:raise ValueError('Nie znaleziono lokalnego pokoju.')
  elif action=='delete':
   if not room:raise ValueError('Nie znaleziono lokalnego pokoju.')
   if room['id'] in value['assignments'].values():raise ValueError('Najpierw odłącz głośniki od tego lokalnego pokoju.')
   value['rooms'].remove(room)
  elif action=='map':
   if not room:raise ValueError('Nie znaleziono lokalnego pokoju.')
   ident=data.get('ha_area_id')
   if not isinstance(ident,str):raise ValueError('Wybierz pokój HA do mapowania.')
   if ident:
    from panel_areas import areas
    match=next((a for a in areas() if a['id']==ident),None)
    if match is None:raise ValueError('Pokój nie istnieje w HA. Odśwież listę.')
    room.update(ha_area_id=ident,ha_name=match['name'])
   else:room.pop('ha_area_id',None);room.pop('ha_name',None)
  elif action in ('assign','speaker_name'):
   from speaker_registry import resolve
   speaker=resolve(data.get('speaker_id'),root)
   if speaker.get('driver')!='managed':raise ValueError('Ta funkcja wymaga profilu zarządzanego głośnika.')
   if action=='speaker_name':
    from speaker_settings import save as save_settings,settings
    save_settings(root,speaker['speaker_id'],{'name':_name(data.get('name')),'expected_revision':settings(root,speaker['speaker_id'])['revision']})
   else:
    if data.get('room_id') and room is None:raise ValueError('Nie znaleziono lokalnego pokoju.')
    if room and room.get('ha_area_id'):
     # This user action applies an explicit mapping to HA. Never infer a room
     # from names, and never report success before HA confirms its device area.
     from device_onboarding import preflight
     if not speaker.get('profile_ready'):preflight(speaker['discovery_id'],root)
     from speaker_rooms import read,save as save_ha
     before=read(speaker['speaker_id'],root)
     save_ha(speaker['speaker_id'],room['ha_area_id'],before['expected'],root)
    if room:value['assignments'][speaker['discovery_id']]=room['id']
    else:value['assignments'].pop(speaker['discovery_id'],None)
  else:raise ValueError('Nieznana czynność lokalnych pokoi.')
  atomic_json(_path(root),value)
 # Materialize the local name into per-speaker context, preserving HA device IDs.
 from device_onboarding import profiles
 from speaker_settings import config_root
 for profile in profiles(root).values():config_root(root,profile['key'],profile=profile)
 return snapshot(root)
