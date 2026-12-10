"""Canonical speaker registry: the same status, identity and capabilities for both generations."""
import re,time
from pathlib import Path
from panel_data import read_json,services
from device_onboarding import profiles,key_for,manager_ready,storage
STATUS_LABELS={'network_mismatch':'Poza wybraną siecią','address_changed':'Wykryto nowy adres','active':'Aktywny','restarting':'Ponowne uruchamianie','starting':'Uruchamianie','stopping':'Zatrzymywanie','testing':'Testowanie','queued':'Oczekuje','ready':'Gotowy','discovered':'Wykryty','offline':'Nieaktywny','error':'Błąd'}

def canonical_id(speaker_id,root):
 if speaker_id=='all':return speaker_id
 aliases=read_json(Path(root).parent/'runtime/speaker_id_aliases.json',{})
 target=aliases.get(speaker_id,speaker_id)
 if target!='primary' and not re.fullmatch('[a-f0-9]{16}',target):raise ValueError('Nieprawidłowy głośnik.')
 return target

def primary_identity(root):
 root=Path(root)
 saved=read_json(root.parent/'runtime/speaker_primary.json',{})
 return saved.get('voice_device') or read_json(root/'voice_device.json',{})
def legacy_present(root):
 value=primary_identity(root);deployment=read_json(Path(root)/'deployment.json',{})
 network=read_json(Path(root)/'linux_network.json',{})
 return deployment.get('legacy_primary',True) is not False and bool(value.get('ip_address') and (not network or network.get('mini_ip')==value.get('ip_address')))

def speaker_root(speaker_id,root,require=False):
 speaker_id=canonical_id(speaker_id,root)
 if speaker_id=='primary':return Path(root)
 if not re.fullmatch('[a-f0-9]{16}',speaker_id):raise ValueError('Nieprawidłowy głośnik.')
 path=Path(root).parent/'runtime/device_agents'/speaker_id/'app'
 if require and not path.is_dir():raise ValueError('Najpierw uruchom agenta tego głośnika.')
 return path

def speakers(root,service_state=None):
 root=Path(root);service_state=services() if service_state is None else service_state
 primary=primary_identity(root);network=read_json(root/'linux_network.json',{})
 scan=read_json(root/'panel_devices.json',{});known=profiles(root);ready=manager_ready(root)
 prefs_dir=root.parent/'runtime/speaker_preferences'
 def preference(key):return read_json(prefs_dir/(key+'.json'),{})
 meta=preference('primary');voice=read_json(root/'voice_device.json',primary)
 active=all(service_state.get(name,{}).get('state')=='active' for name in ('mini-voice.service','mini-network.service'))
 transition=read_json(root.parent/'runtime/primary_control.json',{})
 state='active' if active else 'offline'
 if transition.get('state') in ('starting','stopping') and time.time()-transition.get('updated',0)<40:state=transition['state']
 elif not active and transition.get('state')=='error':state='error'
 primary_discovery=next((d for d in scan.get('devices',[]) if d.get('ip')==primary.get('ip_address')), {})
 legacy_model=primary_discovery.get('model') or primary.get('model') or 'Google Home Mini'
 result=[{'speaker_id':'primary','id':'primary','discovery_id':primary_discovery.get('id'),'name':meta.get('name',voice.get('name','Google Home Mini')),'room':voice.get('room',''),'ip':primary.get('ip_address',network.get('mini_ip')),'mac':network.get('mini_mac'),'model':legacy_model,'generation':2 if legacy_model=='Google Nest Mini' else 1,'driver':'primary','standalone':False,'resume_on_startup':read_json(root/'deployment.json',{}).get('legacy_primary_enabled',True),'status':state,'status_label':STATUS_LABELS[state],'profile_ready':True,'agent_available':True,'configured':True,'port':8009,'report':{},'discovered_at':primary_discovery.get('discovered_at'),'isolated_context':True}]
 if not legacy_present(root):result=[]
 items={d.get('id'):d for d in scan.get('devices',[]) if d.get('id') and (not legacy_present(root) or d.get('ip')!=primary.get('ip_address'))}
 for device_id,profile in known.items():items[device_id]={**items.get(device_id,{}),**profile}
 discovered={d.get('id'):d for d in scan.get('devices',[]) if d.get('id')}
 for device_id,item in items.items():
  if item.get('model') not in ('Google Home Mini','Google Nest Mini'):continue
  profile=known.get(device_id);key=key_for(device_id);meta=preference(key)
  raw=profile.get('state') if profile else None
  state={'checked':'ready','failed':'error','active':'active','starting':'starting','restarting':'restarting','testing':'testing','queued':'queued','stopping':'stopping'}.get(raw,'discovered')
  if state in ('active','starting','testing','queued','stopping','restarting') and not ready:state='offline'
  if profile and profile.get('test',{}).get('state')=='finishing' and profile.get('test',{}).get('mode')=='test' and state=='testing':state='stopping'
  new=discovered.get(device_id,{})
  if state=='active' and 0<=time.time()-scan.get('scanned_at',0)<=300 and new.get('ip') and new['ip']!=item['ip']:state='address_changed'
  result.append({'speaker_id':key,'id':key,'discovery_id':device_id,'name':meta.get('name',item.get('name',item['model'])),'room':item.get('room',''),'ip':item['ip'],'mac':item.get('mac'),'model':item['model'],'generation':2 if item['model']=='Google Nest Mini' else 1,'driver':'managed','resume_on_startup':profile.get('desired_mode','agent' if raw in ('active','starting','restarting') else None)=='agent' if profile else False,'status':state,'status_label':STATUS_LABELS[state],'profile_ready':profile is not None,'standalone':bool(profile and profile.get('standalone')),'agent_available':bool(profile and profile.get('agent_available')),'configured':False,'port':8009,'report':profile.get('test',{}) if profile else {},'discovered_at':item.get('discovered_at'),'isolated_context':True})
 for item in result:
  from speaker_firmware import public_metadata
  discovery=primary_discovery if item['driver']=='primary' else discovered.get(item.get('discovery_id'),{})
  item['firmware']=public_metadata(discovery.get('firmware',{}))
  from local_rooms import room_for
  local=room_for(item.get('discovery_id'),root)
  item['local_room_id']=local['id'] if local else None
  item['ha_room']=item.get('room','')
  if local:item['room']=local['name']
  if item['driver']=='managed':
   from speaker_setup import status as setup_status
   item['setup']=setup_status(root,item['speaker_id'],known.get(item['discovery_id']))
  else:item['setup']={'phase':'legacy','busy':False,'configuration_ready':False,'actions':{'start':False},'message':'Przenieś starszy profil do wspólnego menedżera urządzeń.'}
  from speaker_health import health_for
  item['runtime_status_label']='Proces uruchomiony' if item['status']=='active' else item['status_label'];item['health']=health_for(item,root)
  item['status_severity']='red' if item['status']=='error' else 'neutral' if item['status']=='offline' else item['health']['severity']
  if item['status'] in ('active','ready','discovered') and item['driver']=='managed':
   labels={'ready':'Aktywny','inactive':'Wyłączony','waiting_voice':'Oczekuje na połączenie głosowe','awaiting_voice_test':'Oczekuje na próbę głosową','disconnected':'Utracono połączenie głosowe','needs_setup':'Wymaga przygotowania','preparing':'Przygotowywanie','error':'Błąd połączenia','warning':'Wymaga sprawdzenia'}
   item['status_label']=labels.get(item['health']['state'],item['status_label'])
  mapping=primary if item['driver']=='primary' else read_json(root/'device_agent_bindings.json',{}).get(item['discovery_id'],{})
  item['music_configured']=bool(mapping.get('music_assistant_entity_id') and mapping.get('music_assistant_config_entry_id'))
  item['music_entity_id']=mapping.get('music_assistant_entity_id')
  timer_config=read_json(speaker_root(item['speaker_id'],root)/'timer_settings.json',{})
  item['native_timers']=timer_config.get('enabled') is True and timer_config.get('native_voice') is True
  busy=item['status'] in ('active','starting','stopping','testing','queued','restarting','address_changed')
  from device_onboarding import transport_verified
  proof=item['driver']=='primary' or item['profile_ready'] and transport_verified(known[item['discovery_id']],root)
  item['actions']={'check':not busy,'connect':not busy and item['agent_available'] and item['profile_ready'] and proof,'disconnect':busy,'test':not busy and item['driver']=='managed' and item['profile_ready'],'bind':not busy and item['driver']=='managed' and item['profile_ready'],'restart':item['status'] in ('active','address_changed'),'sync_music':item['profile_ready']}
  if item['driver']=='managed' and not busy:
   from network_environment import load,valid_device
   try:valid_device(item['ip'],load(root))
   except (ValueError,OSError):
    item.update(status='network_mismatch',status_label=STATUS_LABELS['network_mismatch'],status_severity='amber')
    item['actions'].update(connect=False,test=False,bind=False)
    try:valid_device(discovered.get(item['discovery_id'],{}).get('ip',''),load(root))
    except (ValueError,OSError):item['actions']['check']=False
 for item in result:
  if item['driver']=='managed' and item.get('profile_ready'):
   from device_onboarding import discovery_identity_conflict
   if discovery_identity_conflict(known[item['discovery_id']],root):
    item.update(status='identity_changed',status_label='Tożsamość głośnika zmieniona',status_severity='amber')
    item['actions']={key:(value if key=='disconnect' else False) for key,value in item['actions'].items()}
    item['setup'].update(blocked_identity=True,message='Pod tym adresem wykryto inną tożsamość głośnika. Po resecie wybierz nowy wpis z aktualnego skanowania.')
    item['setup']['actions']['start']=False
 return result

def resolve(speaker_id,root):
 speaker_id=canonical_id(speaker_id,root)
 matches=[s for s in speakers(root) if s['speaker_id']==speaker_id]
 if len(matches)!=1:raise ValueError('Nieznany głośnik. Odśwież listę.')
 return matches[0]

def control(speaker_id,action,root):
 speaker_id=canonical_id(speaker_id,root)
 if speaker_id=='primary':
  from device_onboarding import _LOCK
  with _LOCK:return _control(speaker_id,action,root)
 return _control(speaker_id,action,root)

def _control(speaker_id,action,root):
 if action not in ('check','connect','disconnect','test','restart','bind','sync_music'):raise ValueError('Nieznana akcja głośnika.')
 speaker=resolve(speaker_id,root)
 if action=='sync_music':
  from speaker_music_binding import sync
  return sync(speaker_id,root)
 if speaker['driver']=='primary':
  if action=='check':return {'ok':True,'status':speaker['status']}
  if action=='bind':return {'ok':True,'room':speaker['room']}
  if action=='test':raise ValueError('Aktywny głośnik sprawdzisz przez zadanie pytania głosem.')
  if not manager_ready(root):raise ValueError('Usługa urządzeń jest niedostępna.')
  from panel_data import atomic_json
  import uuid
  deployment=read_json(Path(root)/'deployment.json',{})
  deployment['legacy_primary_enabled']=action!='disconnect';atomic_json(Path(root)/'deployment.json',deployment)
  verb={'connect':'start_primary','disconnect':'stop_primary','restart':'restart_primary'}[action]
  atomic_json(storage(root,'device_requests')/(uuid.uuid4().hex+'.json'),{'action':verb,'key':'primary','requested':time.time()})
  return {'ok':True,'state':'stopping' if action=='disconnect' else 'starting'}
 from device_onboarding import preflight,request
 device_id=speaker['discovery_id']
 if action=='bind':
  if speaker['status'] in ('active','starting','testing','queued','stopping','restarting'):raise ValueError('Najpierw wyłącz obsługę tego głośnika.')
  profile=preflight(device_id,root)
  from speaker_ha_binding import bind
  binding=bind(profile,root);profile=preflight(device_id,root)
  from speaker_settings import config_root
  config_root(root,speaker_id,profile=profile)
  return {'ok':True,'room':binding['room']}
 if action=='check':return preflight(device_id,root)
 if action=='restart':return request('restart_agent',device_id,root)
 if action in ('connect','test'):
  preflight(device_id,root)
  if action=='connect':
   try:
    from speaker_music_binding import sync
    sync(speaker_id,root)
   except (OSError,ValueError,RuntimeError,TimeoutError):
    import logging
    logging.warning('[speaker-binding] Music Assistant not mapped; voice setup continues')
 return request({'connect':'start_agent','disconnect':'stop_test','test':'start_test'}[action],device_id,root)
