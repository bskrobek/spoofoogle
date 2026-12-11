"""Per-speaker process supervisor and fixed allowlisted primary-service adapter."""
import logging,signal,subprocess,sys,time
from pathlib import Path
from device_onboarding import profile_path,storage,neighbor
from panel_data import atomic_json,read_json
ROOT=Path(__file__).resolve().parent
MAX_WORKERS=None

def agent_report_ready(report,started):
 return report.get('mode')=='agent' and report.get('state')=='active' and isinstance(report.get('started'),(int,float)) and report['started']>=started

def primary_command(action):
 commands={'start_primary':['systemctl','start','mini-voice.service','mini-network.service'],'stop_primary':['systemctl','stop','mini-network.service','mini-voice.service'],'restart_primary':['systemctl','restart','mini-voice.service','mini-network.service']}
 if action not in commands:raise ValueError('Unsupported primary action')
 return commands[action]

class Supervisor:
 def __init__(self,root=ROOT):
  self.root=Path(root);self.workers={};self.scan_version=None;self.retry_after={};self.max_workers=read_json(self.root/'deployment.json',{}).get('max_speakers',MAX_WORKERS)
  if self.max_workers is not None and (type(self.max_workers) is not int or self.max_workers<1):raise ValueError('Invalid speaker process limit')
 def start(self,key,mode):
  from speaker_retirement import retired
  if retired(self.root,key):raise ValueError('Ten profil został usunięty ze Spoofoogle.')
  from provisioning_control import paused
  if paused(self.root):raise ValueError('Obsługa jest wstrzymana na czas konfiguracji Google Home.')
  if mode not in ('test','setup','agent'):raise ValueError('Unsupported mode')
  if key in self.workers:raise ValueError('Speaker is already running')
  if self.max_workers is not None and len(self.workers)>=self.max_workers:raise ValueError('Speaker process limit reached')
  profile=read_json(profile_path(self.root,key),{})
  from device_onboarding import key_for
  if not profile.get('id') or key_for(profile['id'])!=key:raise ValueError('Profile identity does not match key')
  if profile.get('state')!='queued' or not 0<=time.time()-profile.get('checked_at',0)<=330:raise ValueError('Stale profile')
  if any(w['ip']==profile.get('ip') for w in self.workers.values()):raise ValueError('Duplicate speaker IP')
  from network_environment import load,resolve_peer
  from device_test_worker import validate_profile
  network=load(self.root);validate_profile(profile,network)
  try:actual_mac=neighbor(profile['ip'],root=self.root)
  except ValueError:actual_mac=resolve_peer(network,profile['ip'])
  if actual_mac!=profile['mac']:raise ValueError('Speaker identity changed')
  if mode in ('agent','setup'):
   from device_agent_environment import binding_for
   binding_for(profile,self.root)
  profile['state']='starting' if mode=='agent' else 'testing';atomic_json(profile_path(self.root,key),profile)
  started=time.time();process=subprocess.Popen([sys.executable,'-u','-B',str(self.root/'device_test_worker.py'),'--key',key,'--mode',mode],stdin=subprocess.DEVNULL)
  self.workers[key]={'process':process,'mode':mode,'started':started,'deadline':None if mode=='agent' else time.monotonic()+(915 if mode=='setup' else 195),'ip':profile['ip']}
 def stop(self,key):
  if key in self.workers:
   worker=self.workers[key];worker.pop('restart',None);worker.pop('next_ip',None)
   if worker['process'].poll() is None:worker['process'].terminate()
   worker['deadline']=time.monotonic()+25
  else:
   profile=read_json(profile_path(self.root,key),{})
   if profile:profile['state']='checked';atomic_json(profile_path(self.root,key),profile)
 def restart(self,key):
  worker=self.workers.get(key)
  if worker is None or worker['mode']!='agent':raise ValueError('Speaker agent is not running')
  if worker.get('restart') is not None:raise ValueError('Speaker restart is already pending')
  profile=read_json(profile_path(self.root,key),{})
  identity={name:profile[name] for name in ('id','ip','mac','model')}
  self.stop(key);worker['restart']=identity
  profile['state']='restarting';atomic_json(profile_path(self.root,key),profile)
 def promote(self,key):
  worker=self.workers.get(key)
  if worker is None or worker['mode']!='setup' or worker['process'].poll() is not None:raise ValueError('Setup transport is not active')
  from device_onboarding import transport_verified
  from device_agent_environment import binding_for
  profile=read_json(profile_path(self.root,key),{})
  binding_for(profile,self.root)
  if profile.get('ip')!=worker['ip'] or not transport_verified(profile,self.root):raise ValueError('Setup response was not verified')
  worker['mode']='agent';worker['deadline']=None
  profile.update(state='active',desired_mode='agent');atomic_json(profile_path(self.root,key),profile)
 def reconcile(self):
  scan=read_json(self.root/'panel_devices.json',{})
  if scan.get('scanned_at')==self.scan_version or not 0<=time.time()-scan.get('scanned_at',0)<=300:return
  self.scan_version=scan.get('scanned_at')
  from device_onboarding import target
  for key,worker in list(self.workers.items()):
   if worker['mode']!='agent' or worker.get('restart') is not None:continue
   profile=read_json(profile_path(self.root,key),{})
   matches=[d for d in scan.get('devices',[]) if d.get('id')==profile.get('id')]
   if len(matches)!=1 or matches[0].get('ip')==profile.get('ip'):continue
   try:
    item=target(profile['id'],self.root)
    if item['model']!=profile['model'] or neighbor(item['ip'],root=self.root)!=profile['mac']:raise ValueError('Rediscovered identity differs')
    self.restart(key);worker['next_ip']=item['ip']
   except Exception as error:logging.warning('Speaker address migration rejected: %s',type(error).__name__)
 def tick(self):
  from device_test_worker import restore_network
  network=read_json(self.root/'linux_network.json',{})
  for key,worker in list(self.workers.items()):
   process=worker['process'];deadline=worker['deadline']
   if process.poll() is not None or deadline is not None and time.monotonic()>deadline:
    forced=False
    if process.poll() is None:
     process.terminate()
     try:process.wait(timeout=15)
     except subprocess.TimeoutExpired:forced=True;process.kill();process.wait()
    profile=read_json(profile_path(self.root,key),{})
    if process.returncode!=0:restore_network(profile,network)
    profile['state']='checked' if process.returncode==0 else 'failed';atomic_json(profile_path(self.root,key),profile)
    del self.workers[key]
    if worker.get('restart') is None and profile.get('desired_mode')=='agent':
     failures=self.retry_after.get(key,(0,0))[1]+1
     self.retry_after[key]=(time.monotonic()+min(60,5*2**min(failures-1,4)),failures)
    if worker.get('restart') is not None and profile.get('desired_mode','agent')=='agent':
     try:
      if forced:raise TimeoutError('Speaker did not stop gracefully')
      if any(profile.get(name)!=value for name,value in worker['restart'].items()):raise ValueError('Speaker identity changed during restart')
      if worker.get('next_ip'):
       from device_onboarding import target
       item=target(profile['id'],self.root)
       if item['ip']!=worker['next_ip'] or neighbor(item['ip'],root=self.root)!=profile['mac']:raise ValueError('Rediscovered identity changed')
       profile['ip']=item['ip']
      profile.update(state='queued',checked_at=time.time());atomic_json(profile_path(self.root,key),profile)
      self.start(key,'agent')
     except Exception as error:
      profile.update(state='failed',error_type=type(error).__name__);atomic_json(profile_path(self.root,key),profile)
      logging.warning('Speaker restart failed: %s',type(error).__name__)
    continue
   report=read_json(storage(self.root,'device_tests')/(key+'.json'),{})
   if agent_report_ready(report,worker['started']):
    profile=read_json(profile_path(self.root,key),{})
    if profile.get('state')=='starting':profile['state']='active';atomic_json(profile_path(self.root,key),profile);self.retry_after.pop(key,None)
 def resume_requested(self):
  from provisioning_control import paused
  if paused(self.root):return
  from device_onboarding import transport_verified,target,key_for
  for path in storage(self.root,'device_profiles').glob('*.json'):
   profile=read_json(path,{})
   key=path.stem
   if not profile.get('id') or key_for(profile['id'])!=key:continue
   if key in self.workers or profile.get('desired_mode')!='agent' or profile.get('state') not in ('failed','checked') or time.monotonic()<self.retry_after.get(key,(0,0))[0]:continue
   attempts=self.retry_after.get(key,(0,0))[1]+1
   try:
    if not transport_verified(profile,self.root):raise ValueError('Missing verified transport')
    item=target(profile['id'],self.root,allow_saved=True)
    if item['model']!=profile['model']:raise ValueError('Model changed')
    if item['ip']!=profile['ip']:
     from network_environment import load,resolve_peer
     if resolve_peer(load(self.root),item['ip'])!=profile['mac']:raise ValueError('Rediscovered identity differs')
     profile['ip']=item['ip']
    from device_resources import allocate
    profile.update(allocate(profile,self.root));profile.update(state='queued',checked_at=time.time());atomic_json(path,profile)
    self.start(key,'agent');self.retry_after[key]=(time.monotonic()+5,attempts)
   except Exception as error:
    profile.update(state='failed',error_type=type(error).__name__);atomic_json(path,profile)
    self.retry_after[key]=(time.monotonic()+min(60,5*2**min(attempts-1,4)),attempts)
   break
 def close(self):
  for worker in self.workers.values():
   if worker['process'].poll() is None:worker['process'].terminate()
  for worker in self.workers.values():
   process=worker['process']
   try:process.wait(timeout=20)
   except subprocess.TimeoutExpired:process.kill();process.wait()

def recover(supervisor,root):
 from device_test_worker import restore_network
 from device_onboarding import transport_verified
 root=Path(root);network=read_json(root/'linux_network.json',{})
 for path in storage(root,'device_profiles').glob('*.json'):
  profile=read_json(path,{})
  if not profile.get('id'):continue
  from device_onboarding import key_for
  if key_for(profile['id'])!=path.stem:continue
  profile['key']=path.stem
  previous=profile.get('state')
  if 'desired_mode' not in profile and previous in ('active','starting','restarting'):profile['desired_mode']='agent'
  try:
   if previous in ('testing','stopping','starting','active','restarting'):restore_network(profile,network)
   profile['state']='checked';atomic_json(path,profile)
   if profile.get('desired_mode')=='agent':
    if not transport_verified(profile,root):raise ValueError('Missing verified transport')
    from device_resources import allocate
    profile.update(allocate(profile,root));profile.update(state='queued',checked_at=time.time());atomic_json(path,profile)
    supervisor.start(profile['key'],'agent')
  except Exception as error:
   profile.update(state='failed',error_type=type(error).__name__);atomic_json(path,profile)
   logging.warning('Speaker recovery failed: %s',type(error).__name__)


def main():
 running=True;supervisor=Supervisor();primary_job=None
 def stop(signum,frame):
  nonlocal running
  running=False
 signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
 state=ROOT.parent/'runtime/device_manager.json'
 from device_test_worker import restore_network
 network=read_json(ROOT/'linux_network.json',{})
 recover(supervisor,ROOT)
 try:
  while running:
   atomic_json(state,{'running':True,'updated':time.time(),'active_keys':list(supervisor.workers),'worker_limit':supervisor.max_workers})
   supervisor.reconcile();supervisor.tick();supervisor.resume_requested()
   try:
    from local_room_ha import supervise as supervise_room_mapping
    supervise_room_mapping(ROOT)
   except Exception as error:logging.warning('Room mapping supervisor failed: %s',type(error).__name__)
   if primary_job is not None:
    process=primary_job['process']
    if process.poll() is not None or time.monotonic()>primary_job['deadline']:
     if process.poll() is None:process.terminate();process.wait(timeout=3)
     atomic_json(ROOT.parent/'runtime/primary_control.json',{'state':'idle' if process.returncode==0 else 'error','updated':time.time()})
     primary_job=None
   for path in sorted(storage(ROOT,'device_requests').glob('*.json'))[:16]:
    job={}
    try:
     if path.stat().st_size>8192:raise ValueError('Oversized job')
     job=read_json(path,{});path.unlink()
     if set(job)!={'action','key','requested'} or not 0<=time.time()-job['requested']<=30:raise ValueError('Expired job')
     key=job['key'];action=job['action']
     if key=='primary':
      if primary_job is not None:raise ValueError('Primary action is still running')
      command=primary_command(action)
      atomic_json(ROOT.parent/'runtime/primary_control.json',{'state':'stopping' if action=='stop_primary' else 'starting','updated':time.time()})
      primary_job={'process':subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL),'deadline':time.monotonic()+30}
     elif action=='stop_test':supervisor.stop(key)
     elif action=='restart_agent':supervisor.restart(key)
     elif action=='promote_setup':supervisor.promote(key)
     elif action in ('start_test','start_setup','start_agent'):supervisor.start(key,'agent' if action=='start_agent' else 'setup' if action=='start_setup' else 'test')
     else:raise ValueError('Unknown job')
    except Exception as error:
     logging.warning('Speaker action failed: %s',type(error).__name__)
     if job.get('key')=='primary':atomic_json(ROOT.parent/'runtime/primary_control.json',{'state':'error','updated':time.time(),'error_type':type(error).__name__})
     elif job.get('key'):
      try:
       profile=read_json(profile_path(ROOT,job['key']),{});profile.update(state='failed',error_type=type(error).__name__);atomic_json(profile_path(ROOT,job['key']),profile)
      except Exception:pass
   time.sleep(.5)
 finally:
  if primary_job is not None and primary_job['process'].poll() is None:primary_job['process'].terminate()
  supervisor.close();atomic_json(state,{'running':False,'updated':time.time(),'active_keys':[]})
if __name__=='__main__':main()
