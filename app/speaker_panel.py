"""One selected-speaker view for every dashboard tab."""
import time,os,shutil
from pathlib import Path
from panel_data import services,turns,diagnostic_transcripts,read_json,get_settings
from speaker_registry import speakers,resolve,speaker_root,canonical_id
from speaker_settings import settings as scoped_settings
from ai_backend_settings import public_state as ai_backend_state

def snapshot(root,selection='all'):
 root=Path(root);selection=canonical_id(selection,root);service=services();items=speakers(root,service)
 if selection!='all' and selection not in {s['speaker_id'] for s in items}:raise ValueError('Nieznany głośnik.')
 # Initialize default/override configuration before reading per-device logs.
 settings=scoped_settings(root,selection)
 data=turns(root,limit=300)
 selected_items=items if selection=='all' else [s for s in items if s['speaker_id']==selection]
 allowed={s['speaker_id'] for s in selected_items}
 data=[row for row in data if row.get('speaker_id','primary') in allowed][-30:]
 transcripts=[];timers=[]
 from mini_timers import snapshot as timer_snapshot
 for speaker in selected_items:
  app=speaker_root(speaker['speaker_id'],root)
  if not app.is_dir():continue
  for row in diagnostic_transcripts(app):transcripts.append({**row,'speaker_id':speaker['speaker_id'],'device_name':speaker['name']})
  for row in timer_snapshot(app):timers.append({**row,'speaker_id':speaker['speaker_id'],'device_name':speaker['name']})
 ok=[row for row in data if row.get('delivery')=='submitted']
 stats={'turns':len(data),'successful':len(ok),'local':sum(row['route'] in ('local','end') for row in data),'processing_average':round(sum(row['processing'] or 0 for row in ok)/len(ok),3) if ok else None,'stt_average':round(sum(row['stt'] for row in ok)/len(ok),3) if ok else None,'voice_memory_bytes':sum(service.get(name,{}).get('memory_bytes') or 0 for name in ('mini-voice.service','mini-device-manager.service')) if selection=='all' else service.get('mini-voice.service',{}).get('memory_bytes') if selection=='primary' else None,'active_speakers':sum(s.get('health',{}).get('state')=='ready' and s.get('health',{}).get('voice_connected') is True for s in items)}
 from deployment_settings import state as environment_state
 from voice_catalog import state as voice_state
 from device_onboarding import manager_ready
 from speaker_arbitration import snapshot as arbitration_snapshot
 disk=shutil.disk_usage(root)
 result={'timestamp':time.time(),'selection':selection,'selected_speaker':selected_items[0] if selection!='all' else None,'speakers':items,'devices':items,'settings':settings,'environment':environment_state(root),'stats':stats,'arbitration':arbitration_snapshot(root,allowed),'turns':data,'transcripts':sorted(transcripts,key=lambda r:r['recorded_utc_seconds'])[-30:],'timers':sorted(timers,key=lambda r:r['created'],reverse=True)[:100],'timers_enabled':selection!='all' and speaker_root(selection,root).is_dir() and read_json(speaker_root(selection,root)/'timer_settings.json',{}).get('enabled') is True,'timer_panel_create':selection!='all' and read_json(speaker_root(selection,root)/'timer_settings.json',{}).get('enabled') is True and read_json(speaker_root(selection,root)/'timer_settings.json',{}).get('native_voice') is not True and read_json(speaker_root(selection,root)/'timer_settings.json',{}).get('native_only') is not True,'voice_catalog':voice_state(root),'services':service,'device_manager_ready':manager_ready(root),'last_scan':read_json(root/'panel_devices.json',{}).get('scanned_at'),'host':{'vcpus':os.cpu_count(),'disk_free_bytes':disk.free,'disk_total_bytes':disk.total},'version':__import__('release_updates').version(root.parent),'updates':__import__('release_updates').public_state(root.parent),'installation_setup':{'tls':__import__('setup_tls').cached_audit(root),'public_config':__import__('setup_public_config').ready(root)},'codex_auth':__import__('codex_auth').manager(root).status(),'ai_backend':ai_backend_state(root),'limits':{'ha_policy_enforced':False}}
 from installation_wizard import status as wizard_status
 from local_rooms import snapshot as room_snapshot
 result['onboarding']=wizard_status(root,ai=result['ai_backend'],codex=result['codex_auth'],services=service)
 result['local_rooms']=room_snapshot(root)
 return result

def timer_action(data,root):
 if not isinstance(data,dict):raise ValueError('Nieprawidłowe żądanie timera.')
 data=dict(data);selection=canonical_id(data.pop('speaker_id','primary'),root)
 if selection=='all':raise ValueError('Najpierw wybierz głośnik.')
 speaker=resolve(selection,root);app=speaker_root(selection,root,require=True)
 if read_json(app/'timer_settings.json',{}).get('native_only') is True and data.get('action') in ('create','test'):raise ValueError('Na tym głośniku ustaw timer głosem. Sterowanie natywne wymaga aktywnej sesji głosowej.')
 from mini_timers import panel_action
 return panel_action(data,app)
