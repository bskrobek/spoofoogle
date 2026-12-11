"""Recoverable writes of selected speaker settings; caller holds config_lock."""
import contextlib,json,logging,os,re,uuid
from pathlib import Path,PurePosixPath
from release_updates import atomic,copy_file,sync_directory
def _journal(project):return Path(project)/'runtime/settings_transaction.json'
def _target(project,name):
 path=PurePosixPath(name)
 if not name or path.is_absolute() or '\\' in name or any(part in ('','.','..') for part in name.split('/')):raise ValueError('Unsafe configuration transaction path')
 target=Path(project)/name
 if not target.parent.resolve().is_relative_to(Path(project).resolve()):raise ValueError('Configuration transaction escaped installation')
 return target
def _restore(project,record):
 if not re.fullmatch('[a-f0-9]{32}',record.get('id','')):raise ValueError('Invalid configuration transaction')
 backup=Path(project)/'runtime/settings_backups'/record['id']
 if backup.is_symlink():raise ValueError('Invalid configuration backup')
 for index,entry in enumerate(record['entries']):
  target=_target(project,entry['path']);kind=entry['kind']
  if kind=='file':copy_file(backup/str(index),target)
  elif kind=='missing':
   if target.is_symlink() or target.is_file():target.unlink()
   elif target.exists():raise ValueError('Configuration rollback path conflict')
  elif kind=='link':
   target.parent.mkdir(parents=True,exist_ok=True)
   pending=target.with_name(target.name+'.restore-'+uuid.uuid4().hex)
   try:pending.symlink_to(entry['target']);os.replace(pending,target)
   finally:pending.unlink(missing_ok=True)
  else:raise ValueError('Invalid configuration backup entry')
  if target.parent.exists():sync_directory(target.parent)

def _discard_completed(project):
 # A durable complete marker already commits the values. Cleanup is retryable
 # housekeeping and must not report a successfully saved change as failed.
 path=_journal(project)
 try:
  path.unlink(missing_ok=True);sync_directory(path.parent)
 except OSError:logging.warning('[configuration] committed journal cleanup deferred')

def recover(project):
 path=_journal(project)
 if not path.exists():return
 record=json.loads(path.read_text(encoding='utf-8'))
 if record.get('phase')=='complete':
  _discard_completed(project);return
 _restore(project,record)
 path.unlink();sync_directory(path.parent)
@contextlib.contextmanager
def transaction(project,paths):
 project=Path(project).resolve();recover(project)
 ident=uuid.uuid4().hex;backup=project/'runtime/settings_backups'/ident
 backup.mkdir(parents=True,mode=0o700);entries=[]
 for target in sorted(set(map(Path,paths))):
  name=target.relative_to(project).as_posix();target=_target(project,name);entry={'path':name}
  if target.is_symlink():entry.update(kind='link',target=os.readlink(target))
  elif target.is_file():
   entry['kind']='file';copy_file(target,backup/str(len(entries)));(backup/str(len(entries))).chmod(0o600)
  elif target.exists():raise ValueError('Configuration file path is a directory')
  else:entry['kind']='missing'
  entries.append(entry)
 record={'id':ident,'phase':'writing','entries':entries}
 atomic(backup/'manifest.json',record);atomic(_journal(project),record)
 try:
  yield
  for entry in entries:
   target=_target(project,entry['path'])
   if target.is_file() and not target.is_symlink():
    with target.open('rb') as current:os.fsync(current.fileno())
   if target.parent.exists():sync_directory(target.parent)
  atomic(_journal(project),{**record,'phase':'complete'})
 except BaseException:
  _restore(project,record);_journal(project).unlink();sync_directory(_journal(project).parent);raise
 else:
  _discard_completed(project)
