"""Typed HA area alias edits only. Never rename rooms, entities or devices."""
import json,time
from pathlib import Path
from ha_entity_catalog import Client
from ha_local_assist import unpack
from speech_preferences import ROOT

def tool(client,name,arguments):return unpack(client.rpc('tools/call',{'name':name,'arguments':arguments}))
def client_ready():
 client=Client(timeout=5)
 tool(client,'ha_get_skill_guide',{'file':'references/safe-refactoring.md'})
 return client

def areas(client=None):
 client=client or client_ready()
 data=tool(client,'ha_list_floors_areas',{'area_fields':['area_id','name','aliases']})
 result=[]
 for floor in data.get('floors',[]):result.extend(floor.get('areas',[]))
 result.extend(data.get('unassigned_areas',[]));result.extend(data.get('orphaned_areas',[]))
 unique={}
 for row in result:
  if isinstance(row,dict) and isinstance(row.get('area_id'),str):
   unique[row['area_id']]={'id':row['area_id'],'name':row.get('name',row['area_id']),'aliases':row.get('aliases') or []}
 return sorted(unique.values(),key=lambda a:a['name'].casefold())

def save_aliases(area_id,aliases,root=ROOT,expected=None):
 if not isinstance(area_id,str) or not isinstance(aliases,list) or len(aliases)>30 or any(
     not isinstance(a,str) or not 1<=len(a.strip())<=80 or any(ord(c)<32 for c in a) for a in aliases):
  raise ValueError('Nieprawidłowe aliasy pomieszczenia.')
 aliases=list(dict.fromkeys(a.strip() for a in aliases))
 client=client_ready();before=next((a for a in areas(client) if a['id']==area_id),None)
 if before is None:raise ValueError('Pomieszczenie nie istnieje w HA. Odśwież listę.')
 if expected is not None and (not isinstance(expected,list) or sorted(expected)!=sorted(before['aliases'])):raise ValueError('Aliasy zmieniły się w HA. Odśwież listę przed zapisem.')
 if sorted(before['aliases'])==sorted(aliases):return {'area':before,'changed':False}
 from panel_data import atomic_json
 # Keep a bounded inverse for this one edit, not a full HA backup.
 atomic_json(Path(root)/'area_aliases_previous.json',{'timestamp':time.time(),'area':before})
 tool(client,'ha_set_area_or_floor',{'kind':'area','id':area_id,'aliases':aliases})
 after=next((a for a in areas(client) if a['id']==area_id),None)
 if after is None or sorted(after['aliases'])!=sorted(aliases):
  raise RuntimeError('Nie można potwierdzić zapisu. Odśwież aliasy przed ponowieniem.')
 return {'area':after,'changed':True}

def save_name(area_id,name,expected_name,root=ROOT,client=None):
 if not isinstance(name,str) or not 1<=len(name.strip())<=80 or any(ord(c)<32 for c in name):
  raise ValueError('Nazwa pokoju musi mieć od 1 do 80 znaków.')
 if area_id is not None and (not isinstance(area_id,str) or not area_id):raise ValueError('Nieprawidłowy pokój.')
 name=name.strip();client=client or client_ready();before=areas(client)
 old=next((a for a in before if a['id']==area_id),None)
 if area_id is None:
  if expected_name is not None:raise ValueError('Nieprawidłowe żądanie nowego pokoju.')
 elif old is None or old['name']!=expected_name:
  raise ValueError('Nazwa pokoju zmieniła się w HA. Odśwież listę.')
 if any(a['name'].casefold()==name.casefold() and a['id']!=area_id for a in before):
  raise ValueError('Pokój o takiej nazwie już istnieje. Wybierz go z listy.')
 if old and old['name']==name:return {'area':old,'areas':before,'changed':False}
 from panel_data import atomic_json
 atomic_json(Path(root)/'area_name_previous.json',{'timestamp':time.time(),'area':old,'requested_name':name})
 tool(client,'ha_set_area_or_floor',{'kind':'area','name':name,**({'id':area_id} if area_id else {})})
 after=areas(client)
 matches=[a for a in after if a['id']==area_id] if area_id else [a for a in after if a['name']==name and a['id'] not in {b['id'] for b in before}]
 if len(matches)!=1 or matches[0]['name']!=name:raise RuntimeError('Nie potwierdzono nazwy w HA. Odśwież listę przed ponowieniem.')
 return {'area':matches[0],'areas':after,'changed':True}
