"""Bounded, allowlisted setup evidence. Never export raw logs, identities or credentials."""
import collections,datetime,hashlib,json,math,os,re,ssl,stat,sys,time,shutil
from pathlib import Path
from panel_data import atomic_json
from speaker_transport_profiles import BOOTSTRAP_HOSTS

HOSTS=frozenset(BOOTSTRAP_HOSTS+('assistant-s3-pa.googleapis.com','connectivitycheck.gstatic.com'))
PHASES=frozenset(('queued','checking','scanning','preparing_tls','binding','starting','awaiting_restart','starting_capture','capturing','awaiting_voice','awaiting_reconnect','awaiting_confirmation','activating','ready','error','cancelled','interrupted'))
CHECKS=('device','tls','private_config','public_config','transport_test','native_response')
EXCEPTIONS=frozenset(('ValueError','PermissionError','TimeoutError','ConnectionError','ConnectionRefusedError','ConnectionResetError','HTTPError','URLError','SSLError','OSError','RuntimeError','CalledProcessError','TimeoutExpired','FileNotFoundError','ProcessLookupError','BrokenPipeError'))
TLS_REASONS=frozenset(('TLSV1_ALERT_UNKNOWN_CA','TLSV1_ALERT_BAD_CERTIFICATE','CERTIFICATE_VERIFY_FAILED','UNEXPECTED_EOF_WHILE_READING','SSLV3_ALERT_BAD_CERTIFICATE','WRONG_VERSION_NUMBER','TLSV1_ALERT_PROTOCOL_VERSION','UNSUPPORTED_PROTOCOL','NO_SHARED_CIPHER','SSLV3_ALERT_CERTIFICATE_UNKNOWN','TLSV1_ALERT_CERTIFICATE_EXPIRED','SSLV3_ALERT_HANDSHAKE_FAILURE','TLSV1_ALERT_INTERNAL_ERROR'))
OPERATIONS=frozenset(('local_public_baseconfig','owned_device_baseconfig','live_google_baseconfig','owned_oauth_capture','local_gcm_registration','play_log'))
COUNTERS=('tls_accepted','s3_tls_accepted','tls_rejected','audio_requests','response_submitted','connectivity_errors')
MAX_EVENTS=160
MAX_JSON=131072
MAX_HISTORY=262144
MAX_WORKER=262144
MAX_LOG=262144

def _key(key):
 if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{16}',key):raise ValueError('Nieprawidłowy głośnik.')
 return key

def _read(path,project,limit=MAX_JSON,tail=False):
 try:
  path=Path(path)
  if path.is_symlink() or not path.resolve().is_relative_to(Path(project).resolve()):return None
  fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_BINARY',0))
  with os.fdopen(fd,'rb') as source:
   info=os.fstat(source.fileno())
   if not stat.S_ISREG(info.st_mode) or not tail and info.st_size>limit:return None
   offset=max(0,info.st_size-limit) if tail else 0
   source.seek(offset);data=source.read(limit+1)
   if len(data)>limit:return None
   if tail and offset:data=data.partition(b'\n')[2]
  return data
 except (OSError,ValueError):return None

def _json(path,project,default=None,limit=MAX_JSON):
 raw=_read(path,project,limit)
 try:return json.loads(raw) if raw is not None else default
 except (ValueError,UnicodeError,RecursionError):return default

def _dict(path,project,limit=MAX_JSON):
 value=_json(path,project,{},limit)
 return value if isinstance(value,dict) else {}

def _number(value,maximum=4294967295):
 return value if type(value) is int and 0<=value<=maximum else None

def _stamp(value,now):
 try:return float(value) if type(value) in (int,float) and math.isfinite(value) and 0<value<=now+60 else None
 except OverflowError:return None

def _boolean(value):return value if type(value) is bool else None

def _enum(value,allowed):return value if isinstance(value,str) and value in allowed else None

def _checks(value):
 value=value if isinstance(value,dict) else {}
 return {key:value[key] for key in CHECKS if type(value.get(key)) is bool}

def _errors():
 from speaker_setup import ERRORS
 return frozenset(ERRORS)

def _event(value,now):
 if not isinstance(value,dict):return None
 phase=_enum(value.get('phase'),PHASES);stamp=_stamp(value.get('at'),now)
 attempt=value.get('attempt')
 if not phase or not stamp or not isinstance(attempt,str) or not re.fullmatch('[a-f0-9]{64}',attempt):return None
 return {'attempt':attempt,'at':stamp,'phase':phase,'error_code':_enum(value.get('error_code'),_errors()),'checks':_checks(value.get('checks')),'restart_required':value.get('restart_required') is True,'user_action':_enum(value.get('user_action'),('bootstrap','confirm','reject','cancel')),'evidence':_evidence(value.get('evidence'))}

def record(root,key,state):
 """Best effort; diagnostic storage must never abort device preparation."""
 try:
  key=_key(key);root=Path(root);project=root.parent
  directory=project/'runtime/speaker_setup'/key
  if directory.is_symlink() or not directory.resolve().is_relative_to(project.resolve()):return
  ident=state.get('id');now=time.time()
  if not isinstance(ident,str) or not 1<=len(ident)<=128:return
  value=_event({'attempt':hashlib.sha256(ident.encode()).hexdigest(),'at':state.get('updated',now),'phase':state.get('phase'),'error_code':state.get('error_code'),'checks':state.get('checks'),'restart_required':state.get('restart_required'),'user_action':state.get('user_action'),'evidence':_observe(root,key,state,now)},now)
  if value is None:return
  path=directory/'diagnostic_events.json'
  if path.is_symlink():return
  previous=_json(path,project,[],MAX_HISTORY)
  events=[item for row in previous[-MAX_EVENTS:] if (item:=_event(row,now))] if isinstance(previous,list) else []
  if events and {k:v for k,v in events[-1].items() if k!='at'}=={k:v for k,v in value.items() if k!='at'}:return
  directory.mkdir(parents=True,exist_ok=True,mode=0o700)
  atomic_json(path,(events+[value])[-MAX_EVENTS:]);path.chmod(0o600)
 except (OSError,ValueError,TypeError,OverflowError):return

def _log_evidence(path,project,since,until=None):
 raw=_read(path,project,MAX_LOG,tail=True)
 requests=collections.Counter();tls=collections.Counter();lines=0
 for line in (raw.decode('utf-8','replace').splitlines() if raw else []):
  if len(line)>4096:continue
  try:stamp=datetime.datetime.strptime(line[:23],'%Y-%m-%d %H:%M:%S,%f').timestamp()
  except ValueError:continue
  if since and stamp<since or until and stamp>until:continue
  lines+=1
  match=re.search(r'\[bootstrap-request\] host=(\S+) endpoint=(\w+) method=(\w+) status=(\d{3}) operation=(\S+)',line)
  if match:
   host,endpoint,method,status,operation=match.groups()
   from tls_diagnostic_evidence import public_google_host
   requests[(public_google_host(host) or 'other',_enum(endpoint,('baseconfig','oauth','registration','other')) or 'other',_enum(method,('GET','POST','other')) or 'other',int(status),_enum(operation,OPERATIONS) or 'unmatched')]+=1
  match=re.search(r'\[speaker-transport\].*?host=(\S+) tls_reason=(\S+)',line)
  if match:
   from tls_diagnostic_evidence import public_google_host
   tls[(public_google_host(match[1]) or 'other',_enum(match[2],TLS_REASONS) or 'other')]+=1
 return {'scope':'last_setup_attempt' if since and until else 'since_last_setup_started' if since else 'recent_bounded_tail','log_available':raw is not None,'parsed_lines':lines,'bootstrap_requests':[dict(zip(('host','endpoint','method','status','operation'),key),count=count) for key,count in sorted(requests.items())[:128]],'tls_rejections':[{'host':key[0],'reason':key[1],'count':count} for key,count in sorted(tls.items())[:64]],'omitted_groups':max(0,len(requests)-128)+max(0,len(tls)-64)}

def report(root,key):
 key=_key(key);root=Path(root);project=root.parent;now=time.time()
 directory=project/'runtime/speaker_setup'/key
 profile=_dict(project/'runtime/device_profiles'/(key+'.json'),project)
 state=_dict(directory/'state.json',project)
 if state.get('phase') not in ('ready','error','cancelled','interrupted',None):
  updated=_stamp(state.get('updated'),now)
  if updated and now-updated>20:
   from speaker_setup import alive
   if not alive(state):state={**state,'phase':'interrupted'}
 scan=_dict(root/'panel_devices.json',project)
 from device_onboarding import key_for
 discovered={}
 for row in scan.get('devices',[]) if isinstance(scan.get('devices'),list) else []:
  if isinstance(row,dict):
   try:
    if key_for(row.get('id'))==key:discovered=row;break
   except ValueError:pass
 if not (profile or state or discovered):raise ValueError('Nieznany głośnik. Odśwież listę.')
 model=_enum(profile.get('model') or discovered.get('model'),('Google Home Mini','Google Nest Mini'))
 firmware=discovered.get('firmware',{});firmware=firmware if isinstance(firmware,dict) else {}
 cast=firmware.get('cast_version');build=firmware.get('build_number')
 cast=cast if isinstance(cast,str) and re.fullmatch(r'(?:\d{1,3}\.\d{1,3}\.\d{1,12}|20\d{6}_\d{4}_RC\d{1,3})',cast) else None
 build=str(build) if type(build) is int else build
 build=build if isinstance(build,str) and re.fullmatch(r'\d{1,16}',build) else None
 runtime=_dict(project/'runtime/device_tests'/(key+'.json'),project,MAX_WORKER)
 network=_dict(project/'runtime/device_tests'/(key+'.network.json'),project)
 helper=_dict(project/'runtime/device_bootstrap'/key/'registration_capture_ready.json',project)
 bootstrap=project/'runtime/device_bootstrap'/key
 version_raw=_read(project/'VERSION',project,128)
 version=version_raw.decode('ascii','ignore').strip() if version_raw else ''
 version=version if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)\.[0-9]+)?',version) else None
 events_raw=_json(directory/'diagnostic_events.json',project,[],MAX_HISTORY)
 events=[item for row in events_raw[-MAX_EVENTS:] if (item:=_event(row,now))] if isinstance(events_raw,list) else []
 attempts=[];timeline=[];begins={}
 for event in events:
  attempt=event['attempt']
  if attempt not in attempts:attempts.append(attempt);begins[attempt]=event['at']
  timeline.append({k:v for k,v in event.items() if k not in ('at','attempt')}|{'attempt':attempts.index(attempt)+1,'elapsed_seconds':round(max(0,event['at']-begins[attempt]),3),'at_utc':_utc(event['at'])})
 checks=_checks(state.get('checks'));phase=_enum(state.get('phase'),PHASES)
 error=_enum(state.get('error_code'),_errors())
 capture_path=project/'runtime/device_bootstrap'/key/'registration_capture_ready.json'
 try:capture_current=bool(since:=_stamp(state.get('created'),now)) and capture_path.stat().st_mtime>=since and not capture_path.is_symlink() and capture_path.resolve().is_relative_to(project.resolve())
 except OSError:capture_current=False
 capture={'current_attempt':capture_current,'ready':_boolean(helper.get('ready')),'saved':_boolean(helper.get('capture_saved')),'oauth_requests':_number(helper.get('registration_upstream_requests')),'baseconfig_requests':_number(helper.get('baseconfig_upstream_requests')),'last_http_status':_number(helper.get('last_upstream_status'),599),'last_error_type':_enum(helper.get('last_error_type'),EXCEPTIONS),'device_baseconfig_saved':_boolean(helper.get('baseconfig_saved'))}
 since=_stamp(state.get('created'),now)
 terminal=phase in ('ready','error','cancelled','interrupted')
 ended=_stamp(state.get('updated'),now) if terminal else None
 logs=_log_evidence(project/'logs'/('device_transport_'+key+'.log'),project,since,ended)
 attempt_flow=_flow(events,state,now)
 freshness=_freshness(project,key,runtime,now)
 primary=phase if phase in ('cancelled','interrupted') else (error or 'setup_failed') if phase=='error' else 'setup_confirmed' if phase=='ready' else 'awaiting_user_confirmation' if phase=='awaiting_confirmation' else 'voice_connection_missing' if phase=='awaiting_reconnect' else 'capture_helper_error' if capture['current_attempt'] and capture['last_error_type'] and capture['saved'] is not True else 'oauth_missing' if checks.get('private_config') is False else 'setup_in_progress' if phase else 'setup_not_started'
 findings=[]
 if checks.get('private_config') is False:findings.append('private_bootstrap_missing')
 if checks.get('public_config') is False:findings.append('public_configuration_missing')
 if checks.get('tls') is False:findings.append('tls_files_not_ready')
 if any(row['host']=='assistant-s3-pa.googleapis.com' for row in logs['tls_rejections']):findings.append('s3_tls_rejection_observed')
 if any(row['host'] in BOOTSTRAP_HOSTS for row in logs['tls_rejections']):findings.append('auxiliary_tls_rejection_observed')
 from tls_diagnostic_evidence import report as tls_evidence
 openssl=re.match(r'^OpenSSL ([0-9]+\.[0-9]+\.[0-9]+[a-z]?)\b',ssl.OPENSSL_VERSION)
 return {'schema_version':2,'tls_evidence':tls_evidence(root,runtime,now),'installation':_installation(project,runtime,network,profile),'attempt_flow':attempt_flow,'voice_freshness':freshness,'summary':_summary(primary,phase,attempt_flow),'generated_at_utc':datetime.datetime.fromtimestamp(now,datetime.timezone.utc).isoformat(),'software':{'version':version,'python':'.'.join(map(str,sys.version_info[:3])),'platform':_enum(sys.platform,('linux','win32','darwin')) or 'other','openssl':openssl[1] if openssl else None},'speaker':{'model':model,'generation':1 if model=='Google Home Mini' else 2 if model=='Google Nest Mini' else None,'firmware':{'cast_version':cast,'build_number':build}},'setup':{'phase':phase,'error_code':error,'error_type':_enum(state.get('error_type'),EXCEPTIONS),'checks':checks,'restart_required':_boolean(state.get('restart_required')),'remaining_seconds':_number(state.get('remaining_seconds'),900),'history_available':bool(timeline),'started_at_utc':_utc(since),'last_updated_at_utc':_utc(_stamp(state.get('updated'),now)),'confirmed_at_utc':_utc(_stamp(state.get('confirmed_at'),now))},'capture':capture,'transport':{'worker_state':_enum(runtime.get('state'),('preparing','active','testing','finished','failed')),'worker_mode':_enum(runtime.get('mode'),('agent','setup','test')),'worker_totals':{name:_number(runtime.get(name)) for name in COUNTERS},'network_running':_boolean(network.get('running')),'ipv4_wan_blocked':_boolean(network.get('block_wan')),'ipv6_blocked_by_server':_boolean(runtime.get('ipv6_blocked')),**logs},'assessment':{'primary_code':primary,'findings':findings,'voice_confirmation_is_historical':True},'timeline':timeline,'privacy':{'raw_logs_included':False,'credentials_included':False,'network_identifiers_included':False,'conversation_content_included':False},'limitations':['read_only_snapshot_no_network_probe','worker_totals_may_predate_current_attempt','missing_history_on_older_attempts_is_expected','installation_permissions_describe_report_collector','listener_presence_does_not_verify_process_ownership','log_evidence_is_bounded_and_may_be_incomplete']}


def _utc(stamp):
 return datetime.datetime.fromtimestamp(stamp,datetime.timezone.utc).isoformat() if stamp else None

def _evidence(value):
 value=value if isinstance(value,dict) else {}
 result={k:_number(value.get(k)) for k in ('oauth_requests','baseconfig_requests','s3_connections','audio_requests','responses')}
 result.update({k:_boolean(value.get(k)) for k in ('capture_ready','oauth_saved','network_running','rules_present')})
 result['capture_error']=_enum(value.get('capture_error'),EXCEPTIONS)
 result['http_status']=_number(value.get('http_status'),599)
 return result

def _observe(root,key,state,now):
 project=Path(root).parent;start=_stamp(state.get('created'),now)
 helper_path=project/'runtime/device_bootstrap'/key/'registration_capture_ready.json'
 helper=_dict(helper_path,project)
 try:current=bool(start and helper_path.stat().st_mtime>=start)
 except OSError:current=False
 if not current:helper={}
 worker=_dict(project/'runtime/device_tests'/(key+'.json'),project,MAX_WORKER)
 # Baselines distinguish an active speaker recheck from previously handled speech.
 baseline=state.get('diagnostic_baseline',{});baseline=baseline if isinstance(baseline,dict) else {}
 evidence={target:_delta(worker.get(source),baseline.get(source),worker.get('started'),baseline.get('started')) for target,source in (('s3_connections','s3_tls_accepted'),('audio_requests','audio_requests'),('responses','response_submitted'))}
 network=_dict(project/'runtime/device_tests'/(key+'.network.json'),project)
 health=worker.get('network_health',{});health=health if isinstance(health,dict) else {}
 evidence.update(oauth_requests=helper.get('registration_upstream_requests'),baseconfig_requests=helper.get('baseconfig_upstream_requests'),capture_ready=helper.get('ready'),oauth_saved=helper.get('capture_saved'),capture_error=helper.get('last_error_type'),http_status=helper.get('last_upstream_status'),network_running=network.get('running'),rules_present=health.get('table_present'))
 return _evidence(evidence)

def _delta(value,baseline,started,old_started):
 value=_number(value);baseline=_number(baseline)
 if value is None or baseline is None:return None
 if type(started) in (float,int) and type(old_started) in (float,int) and started>old_started:return value
 return max(0,value-baseline) if value>=baseline else None

def _flow(events,state,now):
 ident=state.get('id');attempt=hashlib.sha256(ident.encode()).hexdigest() if isinstance(ident,str) else None
 selected=sorted((e for e in events if e['attempt']==attempt),key=lambda e:e['at'])
 start=_stamp(state.get('created'),now);phase=_enum(state.get('phase'),PHASES)
 terminal=phase in ('ready','error','cancelled','interrupted')
 end=_stamp(state.get('updated'),now) if terminal else now
 end=max(start,end) if start and end else end
 stages=[]
 for e in selected:
  if stages and stages[-1]['phase']==e['phase']:continue
  stages.append({'phase':e['phase'],'at_utc':_utc(e['at']),'elapsed_seconds':round(max(0,e['at']-(start or selected[0]['at'])),3),'duration_seconds':0})
 for index,stage in enumerate(stages):
  finish=stages[index+1]['elapsed_seconds'] if index+1<len(stages) else max(0,(end or now)-(start or selected[0]['at']))
  stage['duration_seconds']=0 if stage['phase'] in ('ready','error','cancelled','interrupted') else round(max(0,finish-stage['elapsed_seconds']),3)
 milestones={}
 for e in selected:
  for name in ('oauth_requests','baseconfig_requests','s3_connections','audio_requests','responses'):
   if (e['evidence'].get(name) or 0)>0 and name not in milestones:milestones[name]={'first_observed_at_utc':_utc(e['at']),'elapsed_seconds':round(max(0,e['at']-(start or selected[0]['at'])),3)}
 return {'history_available':bool(selected),'history_complete_from_start':bool(selected and selected[0]['phase']=='queued'),'terminal':terminal,'outcome':phase if terminal else 'in_progress' if phase else 'not_started','stopped_at_phase':next((e['phase'] for e in reversed(selected) if e['phase'] not in ('ready','error','cancelled','interrupted')),None) if terminal and phase!='ready' else None,'error_code':_enum(state.get('error_code'),_errors()),'wait_target':{'awaiting_restart':'user_starts_capture','starting_capture':'capture_helper_ready','capturing':'oauth_request_and_saved_configuration','awaiting_voice':'voice_audio_and_response','awaiting_reconnect':'s3_connection','awaiting_confirmation':'user_confirms_audible_response'}.get(next((e['phase'] for e in reversed(selected) if e['phase'] not in ('ready','error','cancelled','interrupted')),phase)),'elapsed_seconds':round(max(0,end-start),3) if start and end else None,'stages':stages,'milestones':milestones,'user_actions':[{'action':e['user_action'],'at_utc':_utc(e['at'])} for e in selected if e['user_action']],'evidence_at_last_event':selected[-1]['evidence'] if selected else None}

def _freshness(project,key,worker,now):
 start=_stamp(worker.get('started'),now)
 def observed(value):
  stamp=_stamp(value,now)
  return {'at_utc':_utc(stamp),'age_seconds':round(now-stamp,3) if stamp and stamp<=now else None,'since_worker_start':bool(stamp and start and stamp>=start)}
 result={name:observed(worker.get(field)) for name,field in (('s3','last_s3_at'),('audio','last_audio_at'),('response','last_response_at'))}
 evidence=_dict(project/'runtime/device_evidence'/(key+'.json'),project)
 if not result['response']['at_utc']:result['response']=observed(evidence.get('verified_at'))
 health=worker.get('network_health',{});health=health if isinstance(health,dict) else {}
 stamp=_stamp(health.get('at'),now);slots=health.get('connection_slots',{});slots=slots if isinstance(slots,dict) else {}
 result.update(worker_started_at_utc=_utc(start),connection_check=observed(stamp),voice_connected=bool(health.get('table_present') is True and (_number(slots.get('voice')) or 0)>0) if stamp and start and stamp>=start and 0<=now-stamp<=30 else None)
 return result

def _installation(project,worker,network,profile):
 from panel_data import services
 service_data=services()
 allowed_states=('active','inactive','failed','activating','deactivating','reloading','unknown')
 system={}
 try:
  with Path('/etc/os-release').open(encoding='utf-8') as source:raw=source.read(16384)
  fields=dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
  for source,target in (('ID','distribution'),('VERSION_ID','version')):
   value=fields.get(source,'').strip('"')
   system[target]=value if re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,31}',value) else None
 except OSError:pass
 health=worker.get('network_health',{});health=health if isinstance(health,dict) else {}
 return {'os':system,'services':{name:_enum((service_data.get(name) or {}).get('state'),allowed_states) for name in ('mini-panel.service','mini-device-manager.service')},'tools_available':{name:shutil.which(name) is not None for name in ('systemctl','ip','nft','iptables','sudo')},'collector_is_root':os.geteuid()==0 if hasattr(os,'geteuid') else None,'runtime_directory_writable':os.access(project/'runtime',os.W_OK),'network_rules_reported_present':_boolean(health.get('table_present')),'network_last_error_type':_enum(health.get('error_type'),EXCEPTIONS),'worker_last_error_type':_enum(worker.get('error_type'),EXCEPTIONS),'firewall_backend':'nftables','port_ownership_checked':False,'listeners':_listeners(profile)}

def _summary(code,phase,flow):
 result={}
 for language in ('pl','en','sv'):
  catalog=_dict(Path(__file__).parent/'locales'/('setup_diagnostics.'+language+'.json'),Path(__file__).parent)
  templates=catalog.get('codes',{});templates=templates if isinstance(templates,dict) else {}
  text=templates.get(code) or catalog.get('fallback')
  result[language]=text if isinstance(text,str) and len(text)<=500 else None
 return {'code':code,'messages':result,'stopped_at_phase':flow['stopped_at_phase'],'elapsed_seconds':flow['elapsed_seconds'],'history_complete':flow['history_complete_from_start']}


def _listeners(profile):
 result={'available':False,'tls_listening':None,'http_listening':None,'ownership_verified':False}
 if sys.platform!='linux':return result
 try:
  from device_test_worker import ports_for
  tls,http=ports_for(profile)
  listening=set()
  for name in ('tcp','tcp6'):
   path=Path('/proc/net')/name
   try:
    with path.open(encoding='ascii') as source:raw=source.read(1048576)
   except OSError:
    if name=='tcp':return result
    continue
   for line in raw.splitlines()[1:]:
    fields=line.split()
    if len(fields)>3 and fields[3]=='0A':
     try:listening.add(int(fields[1].rsplit(':',1)[1],16))
     except (ValueError,IndexError):continue
  result.update(available=True,tls_listening=tls in listening,http_listening=http in listening)
 except (ValueError,KeyError,TypeError,OSError):pass
 return result
