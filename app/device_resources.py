"""Persistent per-UUID ports and nft table allocation, independent of DHCP addresses."""
import contextlib,threading
from pathlib import Path
from panel_data import atomic_json,read_json
from device_onboarding import key_for
_LOCK=threading.RLock()

@contextlib.contextmanager
def locked(root):
 path=Path(root).parent/'runtime/device_resources.lock';path.parent.mkdir(parents=True,exist_ok=True)
 with _LOCK,path.open('a') as handle:
  if __import__('os').name!='nt':
   import fcntl;fcntl.flock(handle,fcntl.LOCK_EX)
  try:yield
  finally:
   if __import__('os').name!='nt':fcntl.flock(handle,fcntl.LOCK_UN)

def allocate(profile,root):
 key=key_for(profile['id']);path=Path(root).parent/'runtime/device_resources.json'
 with locked(root):
  entries=read_json(path,{})
  if key in entries:return dict(entries[key])
  used={p for value in entries.values() for p in (value['tls_port'],value['http_port'])}
  # Reserve historical workers as well; existing allocations keep their ports across migration.
  for file in (Path(root).parent/'runtime/device_profiles').glob('*.json'):
   old=read_json(file,{})
   if not old.get('id') or key_for(old['id']) in entries:continue
   suffix=int(old.get('ip','0.0.0.0').split('.')[-1])
   ports=(old.get('tls_port',9400+suffix),old.get('http_port',10400+suffix))
   if old['id']!=profile['id']:used.update(ports)
  preferred=int(profile['ip'].split('.')[-1])
  for slot in [preferred]+[n for n in range(256) if n!=preferred]:
   pair=(9400+slot,10400+slot)
   if not used.intersection(pair):break
  else:raise ValueError('Brak wolnych portów dla kolejnego głośnika.')
  value={'tls_port':pair[0],'http_port':pair[1],'network_table':'mini_device_'+key}
  entries[key]=value;atomic_json(path,entries);return dict(value)
