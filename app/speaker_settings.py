"""Global defaults plus per-speaker overrides, materialized as live JSON settings."""
import contextlib,json,logging,os,re,threading,uuid
from pathlib import Path
from panel_data import read_json,atomic_json
LOCK=threading.RLock()
FILES=('speech_preferences.json','agent_preferences.json','privacy.json','ha_local_assist.json','voice_device.json','agent_context.json')
@contextlib.contextmanager
def config_lock(root):
 with LOCK:
  path=Path(root).parent/'runtime/speaker_config.lock';path.parent.mkdir(parents=True,exist_ok=True)
  with path.open('a') as lock:
   if os.name!='nt':
    import fcntl;fcntl.flock(lock,fcntl.LOCK_EX)
   try:yield
   finally:
    if os.name!='nt':fcntl.flock(lock,fcntl.LOCK_UN)

def link_atomic(target,path):
 target=Path(target).resolve();path=Path(path)
 if path.is_symlink() and path.resolve()==target:return
 temporary=path.with_name(path.name+'.link-'+uuid.uuid4().hex)
 temporary.symlink_to(target,target_is_directory=target.is_dir());os.replace(temporary,path)

def _base(root):return Path(root).parent/'runtime/speaker_defaults/app'
def _config(root,key):
 if key!='primary' and not re.fullmatch('[a-f0-9]{16}',key):raise ValueError('Nieprawidłowy głośnik.')
 return Path(root).parent/'runtime/speaker_configs'/key/'app'
def _preferences(root,key):return Path(root).parent/'runtime/speaker_preferences'/(key+'.json')


def _migrate_speech_storage(root,base):
 """Persist legacy endings under the existing configuration lock, with backup."""
 from speech_preferences import upgrade,validate
 root=Path(root);base=Path(base);project=root.parent
 original_base=json.loads((base/'speech_preferences.json').read_text(encoding='utf-8-sig'))
 changes=[];seen=set()
 def plan(path,inherited=None,nested=False):
  resolved=path.resolve()
  if resolved in seen:return
  seen.add(resolved)
  value=json.loads(path.read_text(encoding='utf-8-sig'))
  speech=value.get('speech',{}) if nested else value
  if not isinstance(speech,dict) or 'conversation_end_phrases' not in speech:return
  upgraded=upgrade(speech,inherited)
  validate({**(upgrade(inherited) if inherited else {}),**upgraded})
  changes.append((path,value,{**value,'speech':upgraded} if nested else upgraded))
 for path in sorted((project/'runtime/speaker_preferences').glob('*.json')):plan(path,original_base,True)
 for path in sorted((project/'runtime/speaker_configs').glob('*/app/speech_preferences.json')):plan(path)
 # Convert inherited defaults last: an interrupted run can safely resume.
 plan(base/'speech_preferences.json')
 if not changes:return
 backup=project/'runtime/config_migrations'/('conversation-end-'+uuid.uuid4().hex)
 backup.mkdir(parents=True,mode=0o700)
 # Save every original before the first write; only user configuration is touched.
 for path,old,new in changes:
  target=backup/path.relative_to(project);target.parent.mkdir(parents=True,exist_ok=True)
  target.write_bytes(path.read_bytes());target.chmod(0o600)
 try:
  for path,old,new in changes:atomic_json(path,new)
 except BaseException:
  for path,old,new in changes:atomic_json(path,old)
  raise

def initialize(root):
 root=Path(root)
 with config_lock(root):
  from configuration_transaction import recover
  recover(root.parent)
  base=_base(root);base.mkdir(parents=True,exist_ok=True)
  primary=root.parent/'runtime/speaker_primary.json'
  if not primary.exists():
   atomic_json(primary,{'voice_device':read_json(root/'voice_device.json',{}),'ha_policy':read_json(root/'ha_local_assist.json',{})})
  for name in FILES:
   if not (base/name).exists():atomic_json(base/name,read_json(root/name,{}))
  _migrate_speech_storage(root,base)
  for name in ('assistant_backend.json',):
   if (root/name).exists():link_atomic(root/name,base/name)
  if (root.parent/'models').exists():link_atomic(root.parent/'models',base.parent/'models')
  (base/'voice_agent').mkdir(exist_ok=True)
  if (root/'voice_agent/AGENTS.md').exists():link_atomic(root/'voice_agent/AGENTS.md',base/'voice_agent/AGENTS.md')
  if not all((_config(root,'primary')/name).exists() for name in FILES):_materialize(root,'primary')
  for name in FILES:link_atomic(_config(root,'primary')/name,root/name)
 return base

def _write(path,value):
 if not path.exists() or read_json(path,None)!=value:atomic_json(path,value)

def _materialize(root,key,profile=None,*,cleanup=True):
 from speaker_registry import primary_identity
 base=_base(root);app=_config(root,key);app.mkdir(parents=True,exist_ok=True)
 override=read_json(_preferences(root,key),{})
 for name,kind in [('speech_preferences.json','speech'),('agent_preferences.json','agent')]:
  value={**read_json(base/name,{}),**override.get(kind,{})}
  if kind=='speech':
   from speech_preferences import validate
  else:
   from agent_preferences import validate
  _write(app/name,validate(value))
 from agent_context import load as load_context
 context=load_context(base);context['speaker']=override.get('context',{}).get('speaker','')
 _write(app/'agent_context.json',context)
 privacy=read_json(base/'privacy.json',{})
 if 'diagnostics_enabled' in override:privacy.update(save_transcripts=override['diagnostics_enabled'],transcript_until=override.get('diagnostics_until',0))
 if 'transcript_retention_minutes' in override:privacy['transcript_retention_minutes']=override['transcript_retention_minutes']
 _write(app/'privacy.json',privacy)
 original=read_json(root.parent/'runtime/speaker_primary.json',{})
 if key=='primary':device=dict(original.get('voice_device',{}));policy=dict(original.get('ha_policy',{}))
 else:
  from device_onboarding import profiles
  profile=profile or next((p for p in profiles(root).values() if p.get('key')==key),None)
  if profile is None:
   from speaker_registry import resolve
   item=resolve(key,root);profile={'id':item['discovery_id'],'ip':item['ip'],'name':item['name'],'room':item['room']}
  binding=read_json(Path(root)/'device_agent_bindings.json',{}).get(profile['id'],{})
  if profile.get('standalone') is True:binding={}
  device={'name':profile['name'],'room':binding.get('room',profile.get('room','')),'ip_address':profile['ip']}
  for field in ('cast_entity_id','music_assistant_entity_id','music_assistant_config_entry_id'):
   if binding.get(field):device[field]=binding[field]
  policy={k:v for k,v in read_json(base/'ha_local_assist.json',{}).items() if k!='device_id'}
  if binding.get('ha_device_id'):policy['device_id']=binding['ha_device_id']
 if key!='primary':
  from local_rooms import room_for
  local=room_for(profile['id'],root)
  if local:
   device['ha_room']=binding.get('room','');device['ha_area_id']=binding.get('ha_area_id');device['room']=local['name']
 device['standalone']=key!='primary' and profile.get('standalone') is True
 device['name']=override.get('name',device.get('name','Mini'))
 if 'local_first' in override:policy['enabled']=override['local_first']
 else:policy['enabled']=read_json(base/'ha_local_assist.json',{}).get('enabled',False)
 if key!='primary' and profile.get('standalone') is True:policy.update(enabled=False,device_id=None)
 _write(app/'voice_device.json',device);_write(app/'ha_local_assist.json',policy)
 workspace=app/'voice_agent';workspace.mkdir(exist_ok=True)
 if (root/'voice_agent/AGENTS.md').exists():link_atomic(root/'voice_agent/AGENTS.md',workspace/'AGENTS.md')
 if (Path(root)/'assistant_backend.json').exists():link_atomic(Path(root)/'assistant_backend.json',app/'assistant_backend.json')
 if (Path(root).parent/'models').exists():link_atomic(Path(root).parent/'models',app.parent/'models')
 # Existing agent processes read their configuration live through these links.
 if key!='primary':
  actual=Path(root).parent/'runtime/device_agents'/key/'app'
  if actual.is_dir():
   for name in FILES:link_atomic(app/name,actual/name)
   (actual/'voice_agent').mkdir(exist_ok=True)
   if (root/'voice_agent/AGENTS.md').exists():link_atomic(root/'voice_agent/AGENTS.md',actual/'voice_agent/AGENTS.md')
 if cleanup:_cleanup_transcripts(root,key,privacy)
 return app

def _cleanup_transcripts(root,key,privacy):
 if privacy.get('save_transcripts') is not True:
  project=root.parent if key=='primary' else root.parent/'runtime/device_agents'/key
  (project/'logs/transcript_diagnostics.jsonl').unlink(missing_ok=True)

def _save_keys(root,key):
 if key!='all':return [key]
 from device_onboarding import profiles
 from speaker_retirement import retired
 keys={'primary'}|{p.stem for p in (Path(root).parent/'runtime/speaker_preferences').glob('*.json')}
 keys|={profile['key'] for profile in profiles(root).values()}
 return sorted(item for item in keys if item=='primary' or not retired(root,item))

def _prevalidate_save(root,key,data,keys):
 from speech_preferences import validate as speech
 from agent_preferences import validate as agent
 for item in keys:
  override=read_json(_preferences(root,item),{})
  if key!='all':
   if data.get('inherit'):override={name:value for name,value in override.items() if name=='name'}
   override={**override,**{kind:{**override.get(kind,{}),**data[kind]} for kind in ('speech','agent') if kind in data}}
  for filename,kind,validate in [('speech_preferences.json','speech',speech),('agent_preferences.json','agent',agent)]:
   base=read_json(_base(root)/filename,{})
   if key=='all':base={**base,**data.get(kind,{})}
   validate({**base,**override.get(kind,{})})

def _save_paths(root,keys):
 root=Path(root);base=_base(root);paths=[base/name for name in FILES]
 instructions=base/'voice_agent/AGENTS.md'
 if instructions.exists():paths.append(instructions.resolve())
 for key in keys:
  app=_config(root,key);paths.append(_preferences(root,key))
  paths.extend(app/name for name in (*FILES,'assistant_backend.json','voice_agent/AGENTS.md'))
  paths.append(app.parent/'models')
  actual=root.parent/'runtime/device_agents'/key/'app'
  if key!='primary' and actual.is_dir():paths.extend(actual/name for name in (*FILES,'voice_agent/AGENTS.md'))
 return paths

def _assert_readback(result,data):
 for field,value in data.items():
  if field in ('inherit','room'):continue
  actual=result.get(field)
  if field in ('agent','speech','context'):
   for name,item in value.items():
    expected=item.strip() if field=='context' and isinstance(item,str) else item
    if actual.get(name)!=expected:raise RuntimeError('Configuration readback mismatch')
  elif field=='name':
   if result['device']['name']!=value.strip():raise RuntimeError('Configuration readback mismatch')
  elif actual!=value:raise RuntimeError('Configuration readback mismatch')

def config_root(root,key,profile=None):
 from speaker_registry import canonical_id
 key=canonical_id(key,root)
 initialize(root)
 if key=='all':return _base(root)
 with config_lock(root):
  app=_config(root,key)
  if profile is not None or not all((app/name).exists() for name in FILES):return _materialize(Path(root),key,profile=profile)
  workspace=app/'voice_agent';workspace.mkdir(exist_ok=True)
  if (Path(root)/'voice_agent/AGENTS.md').exists():link_atomic(Path(root)/'voice_agent/AGENTS.md',workspace/'AGENTS.md')
  return app

def settings(root,key):
 from speaker_registry import canonical_id
 key=canonical_id(key,root)
 from configuration_contract import describe,runtime_status,build_id
 app=config_root(root,key)
 with config_lock(root):value=describe(app)
 if key=='all':value['runtime']={'state':'defaults','message':'Wartości domyślne. Indywidualne nadpisania głośników pozostają w mocy.'}
 else:
  actual=Path(root) if key=='primary' else Path(root).parent/'runtime/device_agents'/key/'app'
  value['runtime']=runtime_status(actual,value['revision'],build_id(root))
 if key=='all':value['device']={'name':'Wszystkie głośniki','room':'','ip':''}
 value['scope']=key;value['inherited']=key!='all' and not any(k in read_json(_preferences(root,key),{}) for k in ('agent','speech','local_first','diagnostics_enabled','transcript_retention_minutes','context'))
 return value

def save(root,key,data):
 from speaker_registry import canonical_id
 key=canonical_id(key,root)
 from agent_preferences import validate as validate_agent
 from speech_preferences import validate as validate_speech,load as load_speech
 import time
 data=dict(data) if isinstance(data,dict) else data
 if not isinstance(data,dict) or set(data)-{'name','room','agent','speech','local_first','diagnostics_enabled','transcript_retention_minutes','inherit','context','expected_revision'}:raise ValueError('Nieznane ustawienie głośnika.')
 expected=data.pop('expected_revision',None)
 if expected is not None and (not isinstance(expected,str) or not re.fullmatch('[a-f0-9]{64}',expected)):raise ValueError('Nieprawidłowa wersja konfiguracji.')
 current_app=config_root(root,key)
 if data.get('local_first') is True and key not in ('all','primary') and read_json(current_app/'voice_device.json',{}).get('standalone') is True:
  raise ValueError('Ten głośnik działa bez HA. Najpierw zmapuj jego lokalny pokój z Home Assistant.')
 if key=='all' and set(data)&{'name','room','inherit'}:raise ValueError('Najpierw wybierz głośnik.')
 if 'room' in data:
  if data['room']!=settings(root,key)['device']['room']:raise ValueError('Pokój pochodzi z przypisania urządzenia w HA. Zmień go w HA i odśwież powiązanie.')
 if 'name' in data and (not isinstance(data['name'],str) or not 1<=len(data['name'].strip())<=80 or any(ord(c)<32 for c in data['name'])):raise ValueError('Nieprawidłowa nazwa.')
 for flag in ('local_first','diagnostics_enabled','inherit'):
  if flag in data and type(data[flag]) is not bool:raise ValueError('Nieprawidłowy przełącznik.')
 if 'transcript_retention_minutes' in data and (type(data['transcript_retention_minutes']) is not int or not 1<=data['transcript_retention_minutes']<=43200):raise ValueError('Czas przechowywania musi wynosić od 1 minuty do 30 dni.')
 if 'agent' in data and not isinstance(data['agent'],dict):raise ValueError('Nieprawidłowe ustawienia AI.')
 if 'speech' in data and not isinstance(data['speech'],dict):raise ValueError('Nieprawidłowe ustawienia mowy.')
 if 'context' in data:
  if isinstance(data['context'],dict) and isinstance(data['context'].get('instruction_overrides'),dict):
   old=settings(root,key)['context'].get('instruction_overrides',{})
   data['context']={**data['context'],'instruction_overrides':{**old,**data['context']['instruction_overrides']}}
  from agent_context import validate as validate_context
  normalized=validate_context(data['context']);data['context']={name:normalized[name] for name in data['context']}
  if set(data['context'])-({'shared','instruction_overrides'} if key=='all' else {'speaker'}):raise ValueError('Kontekst domu zmień w widoku Wszystkie głośniki; kontekst urządzenia po wybraniu głośnika.')
 if 'agent' in data:validate_agent({**settings(root,key)['agent'],**data['agent']})
 if 'speech' in data:
  from speech_preferences import align_default_prompt
  current_speech=settings(root,key)['speech']
  data['speech']=align_default_prompt(current_speech,data['speech'])
  candidate=validate_speech({**current_speech,**data['speech']})
  if 'voice_command_profiles' in data['speech']:
   from local_voice_commands import validate_profiles
   previous=current_speech.get('voice_command_profiles',{})
   for language,item in candidate['voice_command_profiles'].items():
    old=previous.get(language,{})
    # Existing fields remain valid when a new catalog arrives. Check newly edited
    # phrases strictly before any configuration file is written.
    edited={action:rows for action,rows in item['phrases'].items() if rows!=old.get('phrases',{}).get(action) or item['use_defaults']!=old.get('use_defaults',True) or (action in item['replace_actions'])!=(action in old.get('replace_actions',[]))}
    if edited:validate_profiles({language:{**item,'phrases':edited}})

  data['speech']={name:candidate[name] for name in data['speech']}
  if 'whisper_model' in data['speech'] and candidate['whisper_model']!=settings(root,key)['speech']['whisper_model']:
   from speech_models import whisper_installed
   if not whisper_installed(Path(root),candidate['whisper_model']):raise ValueError('Najpierw pobierz wybrany model Whispera.')
  if 'piper_voice' in data['speech']:
   from voice_catalog import voice_info,verify_model
   voice_info(candidate['piper_voice'],Path(root),require_installed=True)
   if candidate['piper_voice']!=settings(root,key)['speech']['piper_voice']:verify_model(Path(root).parent/'models/piper'/(candidate['piper_voice']+'.onnx'))
 initialize(root)
 with config_lock(root):
  if expected is not None:
   from configuration_contract import describe
   if describe(current_app)['revision']!=expected:raise ValueError('Ustawienia zmieniły się od otwarcia formularza. Odśwież dane przed zapisem.')
  affected=_save_keys(root,key)
  _prevalidate_save(root,key,data,affected)
  from configuration_transaction import transaction
  with transaction(Path(root).parent,_save_paths(root,affected)):
   if key=='all':
    base=_base(root)
    if 'context' in data:
     from agent_context import load as load_context,save_shared
     if 'shared' in data['context']:save_shared(base,data['context']['shared'])
     atomic_json(base/'agent_context.json',{**load_context(base),**data['context']})
    for name,kind in [('agent_preferences.json','agent'),('speech_preferences.json','speech')]:
     if kind in data:atomic_json(base/name,{**read_json(base/name,{}),**data[kind]})
    if 'local_first' in data:
     policy=read_json(base/'ha_local_assist.json',{});policy['enabled']=data['local_first'];atomic_json(base/'ha_local_assist.json',policy)
    if 'diagnostics_enabled' in data:
     policy=read_json(base/'privacy.json',{});continuous=policy.get('save_transcripts') is True and policy.get('transcript_until',0)==0
     policy.update(save_transcripts=data['diagnostics_enabled'],transcript_until=0 if continuous or not data['diagnostics_enabled'] or 'transcript_retention_minutes' in data else time.time()+1800);atomic_json(base/'privacy.json',policy)
    if 'transcript_retention_minutes' in data:
     policy=read_json(base/'privacy.json',{});policy['transcript_retention_minutes']=data['transcript_retention_minutes'];atomic_json(base/'privacy.json',policy)
    for item in affected:_materialize(Path(root),item,cleanup=False)
   else:
    override=read_json(_preferences(root,key),{})
    if data.get('inherit'):override={k:v for k,v in override.items() if k=='name'}
    for field,value in data.items():
     if field in ('inherit','room'):continue
     override[field]={**override.get(field,{}),**value} if field in ('speech','agent','context') else value.strip() if field=='name' else value
    if 'diagnostics_enabled' in data:
     policy=read_json(_base(root)/'privacy.json',{})
     continuous=policy.get('save_transcripts') is True and policy.get('transcript_until',0)==0
     override['diagnostics_until']=0 if continuous or not data['diagnostics_enabled'] or 'transcript_retention_minutes' in data else time.time()+1800
    atomic_json(_preferences(root,key),override);_materialize(Path(root),key,cleanup=False)
   from configuration_contract import describe
   _assert_readback(describe(current_app),data)
  for item in affected:
   try:_cleanup_transcripts(Path(root),item,read_json(_config(root,item)/'privacy.json',{}))
   except OSError:logging.warning('[configuration] transcript cleanup deferred')

 result=settings(root,key)
 try:
  with config_lock(root):
   audit=Path(root).parent/'logs/configuration_changes.json'
   history=read_json(audit,[])
   if not isinstance(history,list):history=[]
   history.append({'recorded_utc_seconds':time.time(),'speaker_id':key,'revision':result['revision'],'fields':sorted(data)})
   atomic_json(audit,history[-100:])
 except OSError:logging.warning('[configuration] audit record unavailable')
 return result
