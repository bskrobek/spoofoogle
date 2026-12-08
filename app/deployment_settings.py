"""Read and validate deployment network from the panel; never change live interception."""
import hashlib,json,subprocess
from pathlib import Path
from panel_data import read_json,atomic_json
from network_environment import load,normalize,detect

def revision(value):return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()

def state(root):
 root=Path(root);configuration={};error=None
 try:configuration=load(root)
 except (OSError,ValueError) as failure:error=str(failure)
 return {'configured':bool(configuration),'configuration':configuration,'revision':revision(configuration),'error':error,
         'installation':{k:v for k,v in read_json(root/'deployment.json',{}).items() if k in ('service_user','project_directory','service_home','legacy_primary')},
         'supported_models':['Google Home Mini','Google Nest Mini']}

def verify_host(c):
 rows=json.loads(subprocess.check_output(['ip','-j','-4','addr','show','dev',c['interface']],text=True,timeout=4))
 prefix=__import__('ipaddress').ip_network(c['subnet']).prefixlen
 if not any(a.get('local')==c['local_ip'] and a.get('prefixlen')==prefix for row in rows for a in row.get('addr_info',[])):raise ValueError('Ten adres i prefiks nie są przypisane do wskazanego interfejsu serwera.')

def save(data,root):
 if not isinstance(data,dict) or not {'configuration','expected_revision'}<=set(data) or set(data)-{'configuration','expected_revision','keep_legacy'}:raise ValueError('Nieprawidłowa konfiguracja środowiska.')
 if 'keep_legacy' in data and type(data['keep_legacy']) is not bool:raise ValueError('Nieprawidłowy profil zgodności.')
 from device_onboarding import _LOCK,profiles,storage,manager_ready
 from speaker_registry import legacy_present
 from panel_data import services
 root=Path(root)
 with _LOCK:
  old=state(root)
  if data['expected_revision']!=old['revision']:raise ValueError('Środowisko zmieniło się. Odśwież formularz.')
  value=data['configuration']
  if not isinstance(value,dict) or set(value)-{'interface','local_ip','subnet','router_ip','router_mac','panel_hosts'}:raise ValueError('Nieznane pole środowiska.')
  # Existing installations retain identity until an explicit, reversible migration.
  keep=bool(old['configuration'].get('mini_ip')) and old['installation'].get('legacy_primary',True) is not False
  if 'keep_legacy' in data and data['keep_legacy']!=keep:raise ValueError('Starszy profil przenieś przez migrację do wspólnego menedżera, zamiast usuwać go z ustawień sieci.')
  value=dict(value)
  for name in ('mini_ip','mini_mac'):
   if name in old['configuration']:value[name]=old['configuration'][name]
  c=normalize(value)
  previous={**old['configuration'],'panel_hosts':old['configuration'].get('panel_hosts',[])}
  candidate={**c,'panel_hosts':c.get('panel_hosts',[])}
  if candidate==previous:return {**old,'changed':False}
  network_changed=any(old['configuration'].get(k)!=c.get(k) for k in ('interface','local_ip','subnet','router_ip','router_mac','mini_ip','mini_mac'))
  if network_changed:
   active={'active','starting','restarting','queued','testing','stopping'}
   if (manager_ready(root) and any(p.get('state') in active for p in profiles(root).values())) or list(storage(root,'device_requests').glob('*.json')):raise ValueError('Najpierw wyłącz obsługę wszystkich głośników, aby zmienić parametry sieci.')
   if legacy_present(root) and any(services().get(unit,{}).get('state')=='active' for unit in ('mini-voice.service','mini-network.service')):raise ValueError('Najpierw wyłącz obsługę głównego głośnika, aby zmienić parametry sieci.')
   verify_host(c)
  atomic_json(root/'linux_network.json',c)
  if network_changed:atomic_json(root/'panel_devices.json',{'scanned_at':0,'devices':[]})
  result=state(root)
  if result['configuration']!=c:raise RuntimeError('Environment readback mismatch')
  return {**result,'changed':True}
