"""Per-device onboarding and bounded test requests. No privileged actions in HTTP."""
import hashlib,ipaddress,json,os,re,socket,subprocess,threading,time,uuid
from pathlib import Path
from panel_data import atomic_json,read_json
_LOCK=threading.Lock()
class DeviceConnectionError(ValueError):pass
class DeviceIdentityChanged(ValueError):pass
class DeviceDiscoveryRequired(ValueError):pass

def discovery_identity_conflict(profile,root,now=None):
 now=time.time() if now is None else now;scan=read_json(Path(root)/'panel_devices.json',{})
 if not 0<=now-scan.get('scanned_at',0)<=300:return False
 return any(d.get('ip')==profile.get('ip') and d.get('id')!=profile.get('id') for d in scan.get('devices',[]))
SAFE_REPORT=('generation','transport_profile','mode','state','started','finished','tls_accepted','s3_tls_accepted','tls_rejected','audio_requests','response_submitted','last_host','error_type','connectivity_errors','connectivity_last_error','ipv6_blocked')

def key_for(device_id):
 if not isinstance(device_id,str) or not 1<=len(device_id)<=150:raise ValueError('Nieprawidłowy identyfikator głośnika.')
 return hashlib.sha256(device_id.encode()).hexdigest()[:16]
def storage(root,kind):
 path=Path(root).parent/'runtime'/kind;path.mkdir(parents=True,exist_ok=True);return path

def target(device_id,root,now=None,allow_saved=False):
 now=time.time() if now is None else now
 scan=read_json(Path(root)/'panel_devices.json',{})
 fresh=0<=now-float(scan.get('scanned_at',0))<=300
 items=[d for d in scan.get('devices',[]) if d.get('id')==device_id] if fresh else []
 if len(items)==1:item=items[0]
 elif allow_saved:
  saved=read_json(profile_path(root,key_for(device_id)),{})
  from speaker_retirement import retired
  if retired(root,key_for(device_id)):raise ValueError('Ten profil został usunięty. Wykryj urządzenie ponownie, aby dodać je od nowa.')
  if saved.get('id')!=device_id or not saved.get('mac'):raise DeviceDiscoveryRequired('Najpierw wykryj głośnik w sieci.')
  if discovery_identity_conflict(saved,root,now):raise DeviceIdentityChanged('Pod tym adresem wykryto inną tożsamość głośnika. Po resecie wybierz nowy wpis z aktualnego skanowania.')
  item={**saved,'port':8009}
 else:raise DeviceDiscoveryRequired('Najpierw odśwież wykrywanie głośników.')
 from network_environment import load,valid_device
 valid_device(item['ip'],load(root))
 if item.get('model') not in ('Google Nest Mini','Google Home Mini') or item.get('port')!=8009:raise ValueError('Profil obsługuje Google Home Mini Gen1 i Nest Mini Gen2.')
 return {k:item[k] for k in ('id','ip','name','model')}

def neighbor(ip,root=None):
 from network_environment import load,neighbor as lookup
 return lookup(ip,load(root or Path(__file__).resolve().parent))


def profile_path(root,key):
 if not re.fullmatch('[a-f0-9]{16}',key):raise ValueError('Nieprawidłowy profil.')
 return storage(root,'device_profiles')/(key+'.json')
def profiles(root):
 result={}
 for path in storage(root,'device_profiles').glob('*.json'):
  if not re.fullmatch('[a-f0-9]{16}',path.stem):continue
  from speaker_retirement import retired
  if retired(root,path.stem):continue
  profile=read_json(path,{})
  if not profile.get('id'):continue
  report=read_json(storage(root,'device_tests')/(path.stem+'.json'),{})
  profile['test']={k:report[k] for k in SAFE_REPORT if k in report}
  result[profile['id']]=profile
 return result

def preflight(device_id,root):
 with _LOCK:
  item=target(device_id,root,allow_saved=True);key=key_for(device_id)
  old=read_json(profile_path(root,key),{})
  if old.get('state') in ('queued','testing','starting','active','stopping','restarting'):raise ValueError('Najpierw zakończ poprzedni test.')
  try:
   with socket.create_connection((item['ip'],8009),timeout=2):pass
  except OSError:raise DeviceConnectionError('Głośnik nie odpowiada w LAN. Sprawdź zasilanie, konfigurację Google Home i aktualny adres IP, a następnie ponów skanowanie.') from None
  mac=neighbor(item['ip'],root=root)
  network=read_json(Path(root)/'linux_network.json',{})
  if mac in {network.get('mini_mac'),network.get('router_mac')}:raise ValueError('Konflikt adresu MAC.')
  if old.get('mac') and old['mac']!=mac:raise ValueError('UUID głośnika wskazuje inny MAC. Profil nie został zmieniony.')
  if old.get('model') and old['model']!=item['model']:raise ValueError('Model zapisanego urządzenia zmienił się.')
  profile={**item,'key':key,'mac':mac,'checked_at':time.time(),'state':'checked','profile':'native-s3','transport_verified':False}
  if old.get('standalone') is True:profile['standalone']=True
  try:
   from device_agent_environment import binding_for
   binding=binding_for(profile,root);profile.update(room=binding['room'],agent_available=True)
  except ValueError:profile['agent_available']=False
  if 'desired_mode' in old:profile['desired_mode']=old['desired_mode']
  from device_resources import allocate
  profile.update(allocate(profile,root))
  from speaker_retirement import marker
  marker(root,key).unlink(missing_ok=True)
  atomic_json(profile_path(root,key),profile)
  return profile

def manager_ready(root):
 state=read_json(Path(root).parent/'runtime/device_manager.json',{})
 return state.get('running') is True and 0<=time.time()-state.get('updated',0)<10

def transport_verified(profile,root):
 key=key_for(profile['id'])
 evidence=read_json(storage(root,'device_evidence')/(key+'.json'),{})
 if evidence.get('id')==profile['id'] and evidence.get('mac')==profile['mac'] and evidence.get('response_submitted',0)>0 and evidence.get('s3_tls_accepted',0)>0:return True
 report=read_json(storage(root,'device_tests')/(key+'.json'),{})
 return bool(report.get('s3_tls_accepted') and report.get('response_submitted'))

def request(action,device_id,root):
 if action not in ('start_test','start_setup','start_agent','stop_test','restart_agent','promote_setup'):raise ValueError('Nieznana akcja głośnika.')
 from provisioning_control import paused
 if action!='stop_test' and paused(root):raise ValueError('Obsługa jest wstrzymana na czas konfiguracji Google Home.')
 if not manager_ready(root):raise ValueError('Najpierw zainstaluj usługę urządzeń na Ubuntu: sudo bash linux/install_device_manager.sh')
 with _LOCK:
  key=key_for(device_id);path=profile_path(root,key);profile=read_json(path,{})
  if profile.get('id')!=device_id:raise ValueError('Najpierw sprawdź połączenie głośnika.')
  if action in ('start_test','start_setup','start_agent'):
   item=target(device_id,root,allow_saved=True)
   if item['ip']!=profile.get('ip') or not 0<=time.time()-profile.get('checked_at',0)<=300:raise ValueError('Sprawdź połączenie ponownie przed testem.')
   if profile.get('state') in ('queued','testing','starting','active','stopping','restarting'):raise ValueError('Test już jest uruchomiony.')
  if action=='restart_agent' and profile.get('state')!='active':raise ValueError('Ponownie uruchomić można tylko aktywną obsługę głośnika.')
  if action in ('start_agent','restart_agent'):
   from device_agent_environment import binding_for
   binding_for(profile,root)
   if not transport_verified(profile,root):raise ValueError('Najpierw wykonaj pomyślny test lokalnej odpowiedzi.')
  if action=='promote_setup':
   from device_agent_environment import binding_for
   binding_for(profile,root)
   if profile.get('state')!='testing' or not transport_verified(profile,root):raise ValueError('Najpierw potwierdź test przygotowania.')
  directory=storage(root,'device_requests')
  if len(list(directory.glob('*.json')))>=16:raise ValueError('Kolejka jest pełna. Odczekaj chwilę.')
  job={'action':action,'key':key,'requested':time.time()}
  if action in ('start_agent','restart_agent'):profile['desired_mode']='agent'
  elif action in ('stop_test','start_test','start_setup'):profile['desired_mode']=None
  if action=='promote_setup':
   atomic_json(directory/(uuid.uuid4().hex+'.json'),job)
   return {'ok':True,'state':'activating'}
  profile['state']='restarting' if action=='restart_agent' else 'queued' if action in ('start_test','start_setup','start_agent') else 'stopping';atomic_json(path,profile)
  atomic_json(directory/(uuid.uuid4().hex+'.json'),job)
  return {'ok':True,'state':profile['state']}
