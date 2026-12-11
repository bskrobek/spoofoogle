"""Local room identities and display names; HA mapping is explicit and verified."""
import contextlib,hashlib,json,os,re,threading,uuid
from pathlib import Path
from panel_data import atomic_json,read_json
_LOCK=threading.RLock()
def _path(root):return Path(root).parent/'runtime/local_rooms.json'
def _data(root):return read_json(_path(root),{'rooms':[],'assignments':{}})

def room_for(device_id,root):
 value=_data(root);ident=value.get('assignments',{}).get(device_id)
 room=next((r for r in value.get('rooms',[]) if r.get('id')==ident),None)
 if room and room.get('ha_managed'):return {**room,'name':room.get('ha_name',room['name'])}
 return room

def snapshot(root):
 value=_data(root)
 names={p.stem:read_json(p,{}).get('name') for p in (Path(root).parent/'runtime/speaker_preferences').glob('*.json')}
 revision=hashlib.sha256(json.dumps([value,names],sort_keys=True,ensure_ascii=True).encode()).hexdigest()
 from local_room_ha import status as mapping_status
 return {**value,'revision':revision,'ha_mapping':mapping_status(root)}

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
  if current['ha_mapping']['busy']:raise ValueError('Trwa stosowanie mapowania HA. Poczekaj na zakończenie.')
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
    assigned=[device for device,room_id in value['assignments'].items() if room_id==room['id']]
    if assigned:
     from local_room_ha import request
     request(root,room,match,assigned,current['revision'])
     return snapshot(root)
    room.update(ha_area_id=ident,ha_name=match['name'])
   else:room.pop('ha_area_id',None);room.pop('ha_name',None)
  elif action=='assign_ha':
   from speaker_registry import resolve
   from panel_areas import areas
   from local_room_ha import request
   speaker=resolve(data.get('speaker_id'),root)
   if speaker.get('driver')!='managed':raise ValueError('Ta funkcja wymaga profilu zarządzanego głośnika.')
   ident=data.get('ha_area_id')
   if not isinstance(ident,str) or not ident or len(ident)>160:raise ValueError('Wybierz pokój HA do mapowania.')
   area=next((a for a in areas() if a['id']==ident),None)
   if area is None:raise ValueError('Pokój nie istnieje w HA. Odśwież listę.')
   # Keep one shared identity for local context and verified HA routing. The UI
   # needs no separate create/map steps, and existing local rooms stay intact.
   linked=next((row for row in value['rooms'] if row.get('ha_area_id')==ident),None)
   created=linked is None
   if created:
    if len(value['rooms'])>=100:raise ValueError('Osiągnięto limit lokalnych pokoi.')
    name=_name(area['name'][:80])
    names={row['name'].casefold() for row in value['rooms']}
    if name.casefold() in names:
     stem=name[:65];index=1
     while (name:=f'{stem} (HA {index})').casefold() in names:index+=1
    linked={'id':uuid.uuid4().hex,'name':name,'ha_area_id':ident,'ha_name':area['name'],'ha_managed':True}
    value['rooms'].append(linked);atomic_json(_path(root),value)
   try:
    request(root,{**linked,'name':area['name']} if linked.get('ha_managed') else linked,area,[speaker['discovery_id']],snapshot(root)['revision'],action='assign',speaker_id=speaker['speaker_id'])
   except Exception:
    if created:
     value['rooms'].remove(linked);atomic_json(_path(root),value)
    raise
   return snapshot(root)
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
     # This explicit choice is applied by the manager; do not claim success
     # before HA confirms each device and previously active agents resume.
     from panel_areas import areas
     area=next((a for a in areas() if a['id']==room['ha_area_id']),None)
     if area is None:raise ValueError('Pokój nie istnieje w HA. Odśwież listę.')
     from local_room_ha import request
     request(root,room,area,[speaker['discovery_id']],current['revision'],action='assign',speaker_id=speaker['speaker_id'])
     return snapshot(root)
    if room:value['assignments'][speaker['discovery_id']]=room['id']
    else:value['assignments'].pop(speaker['discovery_id'],None)
  else:raise ValueError('Nieznana czynność lokalnych pokoi.')
  atomic_json(_path(root),value)
 # Materialize the local name into per-speaker context, preserving HA device IDs.
 from device_onboarding import profiles
 from speaker_settings import config_root
 for profile in profiles(root).values():config_root(root,profile['key'],profile=profile)
 return snapshot(root)
