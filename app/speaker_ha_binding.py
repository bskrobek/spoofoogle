"""Read-only HA registry binding by exact Cast UUID, never by a guessed entity ID."""
import time
from pathlib import Path
from panel_data import read_json,atomic_json
from ha_local_assist import unpack

def uuid_text(value):return str(value).replace('-','').lower()
def select_device(devices,discovery_id,require_area=True):
 matches=[d for d in devices if any(len(pair)==2 and pair[0]=='cast' and uuid_text(pair[1])==uuid_text(discovery_id) for pair in d.get('identifiers',[]))]
 if len(matches)!=1:raise ValueError('Nie znaleziono jednoznacznego urządzenia Cast w HA.')
 device=matches[0]
 entities=[e for e in device.get('entities',[]) if e.get('platform')=='cast' and str(e.get('entity_id','')).startswith('media_player.')]
 if len(entities)!=1:raise ValueError('Nie potwierdzono encji tego głośnika w HA.')
 area=device.get('effective_area_id') or device.get('area_id')
 if require_area and not area:raise ValueError('Najpierw przypisz ten głośnik do pokoju w Home Assistant.')
 return device,entities[0]['entity_id'],area

def bind(profile,root,client=None):
 from ha_entity_catalog import Client
 client=client or Client(timeout=4);deadline=time.monotonic()+15
 def tool(name,args):
  client.timeout=max(.1,min(4,deadline-time.monotonic()))
  if time.monotonic()>=deadline:raise TimeoutError('HA binding deadline')
  return unpack(client.rpc('tools/call',{'name':name,'arguments':args}))
 tool('ha_get_skill_guide',{})
 devices=[]
 for offset in range(0,120,30):
  page=tool('ha_get_device',{'integration':'cast','detail_level':'full','limit':30,'offset':offset})
  devices.extend(page.get('devices',[]))
  if not page.get('has_more'):break
 device,entity,area=select_device(devices,profile['id'])
 path=Path(root)/'device_agent_bindings.json';bindings=read_json(path,{})
 old=bindings.get(profile['id'],{})
 binding={k:v for k,v in old.items() if k in ('music_assistant_entity_id','music_assistant_config_entry_id')}
 from speaker_music_binding import discover
 try:
  music=discover(profile['id'],tool)
  if music:binding.update(music)
 except (OSError,ValueError,RuntimeError,TimeoutError):
  import logging
  logging.warning('[speaker-binding] Music Assistant discovery unavailable; Cast binding preserved')
 binding.update(room=str(area).replace('_',' '),ha_area_id=area,ha_device_id=device['id'],cast_entity_id=entity,expected_mac=profile['mac'])
 bindings[profile['id']]=binding;atomic_json(path,bindings)
 return binding
