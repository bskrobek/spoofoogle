"""Apply explicit local-room HA mappings through the device manager, with durable progress."""
import argparse,contextlib,json,os,re,subprocess,sys,threading,time,uuid
from pathlib import Path
from panel_data import atomic_json,read_json
BUSY={'queued','applying','resuming'}
_LOCK=threading.RLock()
_children={}
MESSAGES={
 'queued':'Mapowanie HA oczekuje na zastosowanie.',
 'applying':'Łączenie przypisanych głośników z pokojem HA…',
 'resuming':'Uruchamianie wcześniej aktywnych głośników…',
 'complete':'Mapowanie HA zostało zastosowane do przypisanych głośników.',
 'failed':'Nie ukończono mapowania HA. Sprawdź szczegóły i ponów zapis.',
 'ha_cast_missing':'Głośnika nie znaleziono w integracji Google Cast w HA.',
 'conflict':'Pokoje lub przypisanie w HA zmieniły się podczas zapisu. Odśwież dane.',
 'apply_failed':'Nie potwierdzono przypisania wszystkich głośników w HA.',
 'resume_failed':'Mapowanie zapisano, ale nie udało się uruchomić wszystkich wcześniej aktywnych głośników.',
 'interrupted':'Przerwano zastosowanie mapowania. Ponów zapis; konfiguracja OAuth pozostaje zachowana.',
}

def _path(root):return Path(root).parent/'runtime/local_room_ha.json'

@contextlib.contextmanager
def locked(root):
 with _LOCK:
  path=_path(root).with_suffix('.lock');path.parent.mkdir(parents=True,exist_ok=True)
  with path.open('a') as lock:
   if os.name!='nt':
    import fcntl;fcntl.flock(lock,fcntl.LOCK_EX)
   try:yield
   finally:
    if os.name!='nt':fcntl.flock(lock,fcntl.LOCK_UN)

def status(root):
 job=read_json(_path(root),{})
 public={k:job[k] for k in ('id','room_id','room_name','ha_area_id','ha_name','phase','applied','updated','total','completed','error_code','resume_failed') if k in job}
 public['busy']=job.get('phase') in BUSY
 public['message']=MESSAGES.get(job.get('error_code'),MESSAGES.get(job.get('phase'),''))
 public['speakers']=[{k:v for k,v in row.items() if k in ('key','name','done','error_code')} for row in job.get('speakers',[])]
 return public

def request(root,room,area,device_ids,revision,action='map',speaker_id=None):
 from release_updates import operation_lock
 with operation_lock(Path(root).parent):return _request(root,room,area,device_ids,revision,action,speaker_id)

def _request(root,room,area,device_ids,revision,action='map',speaker_id=None):
 from device_onboarding import manager_ready,key_for
 from release_updates import BUSY as UPDATE_BUSY
 if read_json(Path(root).parent/'runtime/updates/status.json',{}).get('state') in UPDATE_BUSY:raise ValueError('Trwa aktualizacja aplikacji. Poczekaj na jej zakończenie przed mapowaniem HA.')
 from speaker_registry import resolve
 if not manager_ready(root):raise ValueError('Uruchom obsługę głośników przed zastosowaniem mapowania HA.')
 with locked(root):
  previous=read_json(_path(root),{})
  if previous.get('phase') in BUSY:raise ValueError('Trwa stosowanie mapowania HA. Poczekaj na zakończenie.')
  speakers=[]
  for ident in sorted(set(device_ids)):
   speaker=resolve(key_for(ident),root)
   if speaker['driver']!='managed':raise ValueError('Mapowanie wymaga profilu zarządzanego głośnika.')
   speakers.append({'key':speaker['speaker_id'],'id':ident,'name':speaker['name'],'done':False})
  if not speakers:raise ValueError('Brak głośników do mapowania.')
  ident=uuid.uuid4().hex;now=time.time()
  job={'id':ident,'phase':'queued','created':now,'updated':now,'pid':0,'attempts':0,
       'room_id':room['id'],'room_name':room['name'],'ha_area_id':area['id'],'ha_name':area['name'],
       'revision':revision,'action':action,'speaker_id':speaker_id,'speakers':speakers,
       'total':len(speakers),'completed':0,'applied':False}
  atomic_json(_path(root),job)
 return status(root)

def _update(root,ident,**values):
 with locked(root):
  job=read_json(_path(root),{})
  if job.get('id')!=ident:raise ValueError('Mapping job changed')
  job.update(values,updated=time.time());atomic_json(_path(root),job)
  return job

def _alive(pid,ident):
 if not isinstance(pid,int) or pid<=0:return False
 try:
  parts=Path('/proc')/str(pid)
  if (parts/'stat').read_text().split(') ',1)[1].startswith('Z'):return False
  command=(parts/'cmdline').read_bytes().split(b'\0')
  return any(value.endswith(b'local_room_ha.py') for value in command) and ident.encode() in command
 except (OSError,ValueError,IndexError):return False

def supervise(root):
 """Called by the manager; the panel can restart without killing this operation."""
 for pid,child in list(_children.items()):
  if child.poll() is not None:_children.pop(pid,None)
 with locked(root):
  job=read_json(_path(root),{})
  if job.get('phase') not in BUSY:return
  if job.get('pid') in _children or _alive(job.get('pid'),job.get('id','')):return
  if job.get('attempts',0)>=4:
   _restore_resume_intent(root,job)
   job.update(phase='failed',error_code='interrupted',updated=time.time());atomic_json(_path(root),job);return
  directory=Path(root).parent/'runtime/local_room_ha_jobs'/job['id'];directory.mkdir(parents=True,exist_ok=True,mode=0o700)
  recovery=job.get('attempts',0)>=3
  with (directory/'worker.log').open('ab',buffering=0) as output:
   os.chmod(directory/'worker.log',0o600)
   child=subprocess.Popen([sys.executable,'-u','-B',str(Path(root)/'local_room_ha.py'),'--root',str(Path(root).resolve()),'--job',job['id']]+(['--recover'] if recovery else []),
       stdin=subprocess.DEVNULL,stdout=output,stderr=output)
  _children[child.pid]=child
  job.update(pid=child.pid,attempts=job.get('attempts',0)+1,updated=time.time());atomic_json(_path(root),job)

def _profile(root,key):
 from device_onboarding import profile_path
 return read_json(profile_path(root,key),{})

def _wait_stopped(root,key):
 deadline=time.monotonic()+35
 while _profile(root,key).get('state') in ('active','starting','stopping','testing','queued','restarting'):
  if time.monotonic()>deadline:raise TimeoutError('Speaker stop deadline')
  time.sleep(.25)

def _apply(root,ident,index):
 from speaker_registry import resolve,control
 from speaker_rooms import read,save
 from device_onboarding import preflight
 job=read_json(_path(root),{});row=job['speakers'][index]
 speaker=resolve(row['key'],root)
 if speaker.get('discovery_id')!=row['id']:raise ValueError('Speaker identity changed')
 if not speaker.get('profile_ready'):preflight(row['id'],root)
 profile=_profile(root,row['key'])
 # Persist resume intent BEFORE stopping; it survives worker/manager restarts.
 if 'resume' not in row:
  row['resume']=profile.get('desired_mode')=='agent' or profile.get('state') in ('active','starting','restarting')
  job['speakers'][index]=row;job=_update(root,ident,speakers=job['speakers'])
 if profile.get('state') in ('active','starting','restarting','testing','queued'):control(row['key'],'disconnect',root)
 _wait_stopped(root,row['key'])
 before=read(row['key'],root)
 save(row['key'],job['ha_area_id'],before['expected'],root)
 # Readback in save() binds exact UUID/MAC, preserves identity/OAuth, and clears standalone.
 actual=_profile(root,row['key'])
 if actual.get('standalone') is True:raise ValueError('HA mode not confirmed')
 row['done']=True;row.pop('error_code',None);job['speakers'][index]=row
 _update(root,ident,speakers=job['speakers'],completed=sum(x.get('done') is True for x in job['speakers']))

def _commit(root,job):
 from local_rooms import locked as room_lock,_data,_path as room_path,snapshot
 from panel_areas import areas
 from speaker_ha_binding import area_name
 actual_name=area_name(job['ha_area_id'],areas())
 with room_lock(root):
  data=_data(root);room=next((x for x in data['rooms'] if x['id']==job['room_id']),None)
  if room is None:raise ValueError('Room changed')
  already=room.get('ha_area_id')==job['ha_area_id']
  if job['action']=='assign':
   from device_onboarding import key_for
   row=next(x for x in job['speakers'] if x['key']==job['speaker_id'])
   already=already and data['assignments'].get(row['id'])==room['id']
  if snapshot(root)['revision']!=job['revision'] and not already:raise ValueError('Room revision changed')
  room.update(ha_area_id=job['ha_area_id'],ha_name=actual_name)
  if job['action']=='assign':data['assignments'][row['id']]=room['id']
  atomic_json(room_path(root),data)
 from device_onboarding import profiles
 from speaker_settings import config_root
 for profile in profiles(root).values():config_root(root,profile['key'],profile=profile)

def _restore_resume_intent(root,job):
 from device_onboarding import profile_path
 from speaker_retirement import retired
 for row in job.get('speakers',[]):
  if not row.get('resume') or retired(root,row['key']):continue
  profile=_profile(root,row['key'])
  if profile.get('id')==row['id']:
   profile['desired_mode']='agent';atomic_json(profile_path(root,row['key']),profile)

def _resume(root,job):
 from device_onboarding import preflight,request
 failed=[]
 for row in job['speakers']:
  if not row.get('resume'):continue
  try:
   profile=_profile(root,row['key'])
   if profile.get('state') not in ('active','starting','restarting','queued'):
    profile=preflight(row['id'],root);request('start_agent',profile['id'],root)
   deadline=time.monotonic()+35
   while _profile(root,row['key']).get('state')!='active':
    if time.monotonic()>deadline:raise TimeoutError('Speaker start deadline')
    time.sleep(.25)
  except Exception:
   # Preserve automatic resume even if the device is temporarily offline.
   _restore_resume_intent(root,{'speakers':[row]})
   failed.append(row['key'])
 return failed

def run(root,ident,recover=False):
 root=Path(root)
 with locked(root):
  job=read_json(_path(root),{})
  if job.get('id')!=ident or job.get('phase') not in BUSY:return
 error='interrupted' if recover else None;applied=bool(job.get('applied'))
 try:
  if not recover:
   _update(root,ident,phase='applying')
   for index,row in enumerate(job['speakers']):
    if not row.get('done'):_apply(root,ident,index)
   job=read_json(_path(root),{});_commit(root,job);applied=True
   _update(root,ident,applied=True)
 except Exception as failure:
  from speaker_ha_binding import HABindingError
  error=failure.code if isinstance(failure,HABindingError) else 'apply_failed'
  if error not in MESSAGES:error='apply_failed'
 finally:
  job=_update(root,ident,phase='resuming')
  failed=_resume(root,job)
  _update(root,ident,phase='failed' if error or failed else 'complete',error_code=error or ('resume_failed' if failed else None),
          applied=applied,resume_failed=failed)

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,required=True);parser.add_argument('--job',required=True);parser.add_argument('--recover',action='store_true')
 args=parser.parse_args()
 if not re.fullmatch('[a-f0-9]{32}',args.job):parser.error('Invalid job')
 run(args.root,args.job,recover=args.recover)
