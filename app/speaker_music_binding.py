"""Bind Music Assistant by exact Cast UUID, never names or entity suffixes."""
import re,time
from pathlib import Path
from panel_data import read_json,atomic_json
from speaker_ha_binding import uuid_text
from ha_local_assist import unpack

def select_music_player(devices,discovery_id):
    matches={}
    for device in devices:
        for entity in device.get('entities',[]):
            if entity.get('platform')!='music_assistant' or entity.get('disabled_by') is not None:continue
            eid=entity.get('entity_id','');entry=entity.get('config_entry_id')
            if not re.fullmatch(r'media_player\.[a-z0-9_]+',eid) or not entry:continue
            if uuid_text(entity.get('unique_id',''))!=uuid_text(discovery_id):continue
            matches[eid]={'music_assistant_entity_id':eid,'music_assistant_config_entry_id':entry}
    if len(matches)>1:raise ValueError('Niejednoznaczne powiązanie Music Assistant. Nie wybieram odtwarzacza po nazwie.')
    return next(iter(matches.values()),None)

def discover(discovery_id,tool):
    devices=[]
    for offset in range(0,300,30):
        page=tool('ha_get_device',{'integration':'music_assistant','detail_level':'full','limit':30,'offset':offset})
        devices.extend(page.get('devices',[]))
        if not page.get('has_more'):return select_music_player(devices,discovery_id)
    raise ValueError('Niepełny katalog Music Assistant.')

def sync(speaker_id,root,client=None):
    from speaker_registry import resolve,primary_identity
    from speaker_ha_binding import select_device
    from ha_entity_catalog import Client
    from speaker_settings import config_lock,initialize,_materialize
    root=Path(root);speaker=resolve(speaker_id,root);speaker_id=speaker['speaker_id'];client=client or Client(timeout=4)
    deadline=time.monotonic()+15
    def tool(name,args):
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('Music binding deadline')
        client.timeout=min(4,remaining)
        return unpack(client.rpc('tools/call',{'name':name,'arguments':args}))
    if speaker_id=='primary':source=primary_identity(root)
    else:source=read_json(root/'device_agent_bindings.json',{}).get(speaker['discovery_id'],{})
    cast=source.get('cast_entity_id')
    if not cast:raise ValueError('Brak zweryfikowanej encji Cast.')
    details=tool('ha_get_device',{'entity_id':cast}).get('device',{})
    ids=[v for k,v in details.get('identifiers',[]) if k=='cast']
    ident=speaker.get('discovery_id') or (ids[0] if len(ids)==1 else None)
    _,verified,_=select_device([details],ident,require_area=False)
    if verified!=cast:raise ValueError('Tożsamość Cast nie pasuje do przypisania.')
    mapping=discover(ident,tool)
    if mapping is None:raise ValueError('Nie znaleziono tego głośnika w Music Assistant. Dodaj go w Music Assistant i odśwież powiązanie.')
    initialize(root)
    with config_lock(root):
        if speaker_id=='primary':
            path=root.parent/'runtime/speaker_primary.json';saved=read_json(path,{})
            saved.setdefault('voice_device',{}).update(mapping);atomic_json(path,saved)
        else:
            path=root/'device_agent_bindings.json';saved=read_json(path,{})
            binding=saved.get(speaker['discovery_id'],{})
            if binding.get('expected_mac')!=speaker.get('mac'):raise ValueError('Zmieniła się tożsamość głośnika.')
            binding.update(mapping);saved[speaker['discovery_id']]=binding;atomic_json(path,saved)
        _materialize(root,speaker_id)
    return {'ok':True,**mapping}
