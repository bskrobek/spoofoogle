"""Per-device voice configuration and source snapshot; shared model files only."""
import json,os,shutil,re
from pathlib import Path
from panel_data import read_json,atomic_json
from device_onboarding import key_for
SHARED=('assistant_backend.json','local_temperature_queries.json','linux_network.json','deployment.json','piper_catalog.json')

def binding_for(profile,root):
 if profile.get('standalone') is True:
  from network_environment import mac
  mac(profile.get('mac'))
  return {'room':'','expected_mac':profile['mac'],'standalone':True}
 binding=read_json(Path(root)/'device_agent_bindings.json',{}).get(profile.get('id'))
 if not isinstance(binding,dict) or not binding.get('room'):raise ValueError('Najpierw przypisz głośnik do pokoju HA.')
 if binding.get('expected_mac')!=profile.get('mac'):raise ValueError('Profil HA nie pasuje do adresu MAC głośnika.')
 if not re.fullmatch('[a-f0-9]{32}',binding.get('ha_device_id','')):raise ValueError('Brak zweryfikowanego urządzenia HA.')
 return binding

def prepare(profile,root,namespace='device_agents'):
 if namespace not in ('device_agents','device_checks'):raise ValueError('Invalid device workspace namespace')
 root=Path(root).resolve();binding=binding_for(profile,root);key=key_for(profile['id'])
 base=root.parent/'runtime'/namespace;base.mkdir(parents=True,exist_ok=True)
 project=base/key;project.mkdir(exist_ok=True)
 if project.is_symlink() or not project.resolve().is_relative_to(base.resolve()):raise ValueError('Unsafe agent workspace')
 app=project/'app';app.mkdir(exist_ok=True)
 if app.is_symlink():raise ValueError('Unsafe agent app')
 for source in root.glob('*.py'):
  if source.is_file() and not source.is_symlink():shutil.copy2(source,app/source.name)
 def link(source,target):
  source=source.resolve()
  if target.is_symlink():
   if target.resolve()!=source:raise ValueError('Unexpected agent symlink')
  elif target.exists():raise ValueError('Unexpected existing agent path')
  else:target.symlink_to(source,target_is_directory=source.is_dir())
 link(root/'assets',app/'assets');link(root.parent/'models',project/'models')
 for name in SHARED:
  if (root/name).is_file():link(root/name,app/name)
 # This catalog contains discovered identities only, never live state or secrets.
 if (root/'ha_entity_catalog.json').exists():shutil.copy2(root/'ha_entity_catalog.json',app/'ha_entity_catalog.json')
 workspace=app/'voice_agent';workspace.mkdir(exist_ok=True)
 from speaker_settings import link_atomic
 link_atomic(root/'voice_agent/AGENTS.md',workspace/'AGENTS.md')
 from assistant_instruction_catalog import FILES as instruction_files
 for name in instruction_files:
  if (root/'voice_agent'/name).is_file():link(root/'voice_agent'/name,workspace/name)
 device={'name':profile['name'],'room':binding['room'],'ip_address':profile['ip']}
 for name in ('cast_entity_id','music_assistant_entity_id','music_assistant_config_entry_id'):
  if binding.get(name):device[name]=binding[name]
 atomic_json(app/'voice_device.json',device)
 policy=read_json(root/'ha_local_assist.json',{});policy['device_id']=binding.get('ha_device_id');
 if binding.get('standalone'):policy.update(enabled=False,device_id=None)
 atomic_json(app/'ha_local_assist.json',policy)
 settings=read_json(root/'timer_settings.json',{});settings.setdefault('enabled',True);settings.setdefault('native_voice',True);settings['native_only']=True;atomic_json(app/'timer_settings.json',settings)
 (project/'runtime').mkdir(exist_ok=True)
 from speaker_settings import config_root,link_atomic
 config=config_root(root,key,profile=profile)
 for name in ('speech_preferences.json','agent_preferences.json','privacy.json','ha_local_assist.json','voice_device.json','agent_context.json'):link_atomic(config/name,app/name)
 return app
