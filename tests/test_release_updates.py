import hashlib,io,json,os,shutil,tarfile,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import release_updates as u

class ReleaseUpdateTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.project=Path(self.temp.name)/'installation';self.project.mkdir()
  self.base=u.folder(self.project);self.base.mkdir(parents=True)
  self.old=self.tree(self.project,'0.8.0')
  (self.project/'.venv/bin').mkdir(parents=True);(self.project/'.venv/bin/python').write_text('old environment')
  self.installed={'protocol':1,'version':'0.8.0','data_schema':1,'files':{n:u.digest(self.project/n) for n in self.old}}
  self.installed['files']['SOURCE_MANIFEST.json']=u.digest(self.project/'SOURCE_MANIFEST.json')
  u.atomic(self.base/'installed.json',self.installed)
  self.work=self.base/'stage-test';self.work.mkdir()
  self.rows=self.tree(self.work/'source','0.8.1')
  self.environment=self.base/'env-test';(self.environment/'bin').mkdir(parents=True)
  self.request={'id':'a'*32,'version':'0.8.1','tag':'v0.8.1','requested_at':1}
 def tree(self,root,version):
  root.mkdir(parents=True,exist_ok=True)
  files={'VERSION':version+'\n','app/panel_server.py':'# panel '+version,'app/device_manager.py':'# manager '+version,'app/release_updates.py':'# updater '+version,'linux/requirements.txt':'# fixture','app/obsolete.py':'# old'}
  if version=='0.8.1':files.pop('app/obsolete.py');files['app/new.py']='# new'
  rows=[]
  for name,content in files.items():
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content)
   rows.append({'path':name,'sha256':u.digest(p),'bytes':p.stat().st_size})
  u.atomic(root/'SOURCE_MANIFEST.json',rows)
  return u.validate_tree(root)
 def private_data(self):
  values={'app/agent_context.json':b'{"instruction_overrides":{"pl":"Synthetic user instructions"}}','app/assistant_backend.json':b'{"backend":"deepseek"}','app/assets/certs/local.key.pem':b'synthetic-private-key','app/bootstrap_googleapis_chain.pem':b'synthetic-device-chain','runtime/device_bootstrap/demo/oauth.json':b'{"token":"synthetic"}','runtime/device_profiles/demo.json':b'{"room":"Example"}','runtime/panel_auth.json':b'{"hash":"synthetic"}','models/voice/model.onnx':b'large-model-placeholder','logs/example.log':b'unchanged'}
  for name,data in values.items():
   p=self.project/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
  return values
 def test_source_data_ownership_is_separate(self):
  for name in ('app/assistant_backend.json','app/voice_device.json','app/cert.key.pem','runtime/device_profiles/x.json','models/model.bin','../app/x.py','app/../x.py','/etc/passwd','app\\x.py'):
   self.assertFalse(u.source_path(name),name)
  for name in self.installed['files']:self.assertTrue(u.source_path(name),name)
 def test_manifest_corruption_and_data_claim_are_rejected(self):
  (self.work/'source/app/new.py').write_text('tampered')
  with self.assertRaisesRegex(u.UpdateError,'source_integrity'):u.validate_tree(self.work/'source')
  rows=u.read(self.work/'source/SOURCE_MANIFEST.json',[]);rows.append({'path':'app/assistant_backend.json','bytes':0,'sha256':'0'*64})
  u.atomic(self.work/'source/SOURCE_MANIFEST.json',rows)
  with self.assertRaisesRegex(u.UpdateError,'invalid_manifest'):u.manifest(self.work/'source')
 def test_existing_source_edits_and_missing_files_block_update(self):
  self.assertEqual(u.verify_install(self.project)['version'],'0.8.0')
  (self.project/'app/device_manager.py').write_text('# user edit')
  with self.assertRaisesRegex(u.UpdateError,'local_source_changes'):u.verify_install(self.project)
 def test_source_symlink_cannot_escape_installation(self):
  link=self.project/'app/link.py'
  try:link.symlink_to(self.project/'VERSION')
  except OSError:self.skipTest('Host cannot create symlinks')
  with self.assertRaisesRegex(u.UpdateError,'source_symlink'):u.safe_path(self.project,'app/link.py')
 def test_success_preserves_all_user_data_and_removes_only_obsolete_code(self):
  values=self.private_data()
  with patch.object(u,'active_units',return_value=['mini-device-manager.service','mini-panel.service']),patch.object(u,'systemctl') as ctl,patch.object(u,'start_and_check') as health:
   backup=u.apply_release(self.project,self.work,self.rows,self.installed,self.environment,self.request,Mock())
  self.assertEqual(u.version(self.project),'0.8.1');self.assertFalse((self.project/'app/obsolete.py').exists())
  for name,data in values.items():self.assertEqual((self.project/name).read_bytes(),data,name)
  self.assertEqual((self.base/backup/'data/runtime/panel_auth.json').read_bytes(),values['runtime/panel_auth.json'])
  self.assertTrue((self.base/backup/'complete').is_file())
  self.assertEqual(u.read(self.base/'transaction.json')['phase'],'complete')
  self.assertEqual(u.verify_install(self.project)['version'],'0.8.1')
  self.assertEqual(ctl.call_args_list[0].args,('stop','mini-device-manager.service'))
  health.assert_called_once()
 def test_health_failure_restores_old_code_environment_and_mutated_configuration(self):
  values=self.private_data();calls=[]
  def health(project,units,version):
   calls.append(version)
   if version=='0.8.1':
    (project/'app/assistant_backend.json').write_text('changed by failed new version')
    raise u.UpdateError('health_check_failed')
  with patch.object(u,'active_units',return_value=['mini-panel.service']),patch.object(u,'systemctl'),patch.object(u,'start_and_check',side_effect=health):
   with self.assertRaisesRegex(u.UpdateError,'health_check_failed'):u.apply_release(self.project,self.work,self.rows,self.installed,self.environment,self.request,Mock())
  self.assertEqual(calls,['0.8.1','0.8.0'])
  self.assertEqual(u.version(self.project),'0.8.0');self.assertFalse((self.project/'app/new.py').exists());self.assertTrue((self.project/'app/obsolete.py').exists())
  self.assertFalse((self.project/'.venv').is_symlink());self.assertEqual((self.project/'.venv/bin/python').read_text(),'old environment')
  for name,data in values.items():self.assertEqual((self.project/name).read_bytes(),data,name)
  self.assertEqual(u.read(self.base/'transaction.json')['phase'],'rolled_back');u.verify_install(self.project)
 def test_backup_failure_resumes_old_services_without_applying_source(self):
  with patch.object(u,'active_units',return_value=['mini-panel.service']),patch.object(u,'systemctl'),patch.object(u,'snapshot',side_effect=OSError('full disk')),patch.object(u,'start_and_check') as health:
   with self.assertRaises(OSError):u.apply_release(self.project,self.work,self.rows,self.installed,self.environment,self.request,Mock())
  self.assertEqual(u.version(self.project),'0.8.0');health.assert_called_once_with(self.project,['mini-panel.service'],'0.8.0')
 def test_archive_rejects_traversal_links_duplicates_and_user_files(self):
  for name,kind in (('release/../../escape.py','file'),('release/app/link.py','link'),('release/app/assistant_backend.json','file')):
   archive=self.base/(str(len(name))+kind+'.tar.gz')
   with tarfile.open(archive,'w:gz') as package:
    item=tarfile.TarInfo(name)
    if kind=='link':item.type=tarfile.SYMTYPE;item.linkname='/etc/passwd';package.addfile(item)
    else:item.size=1;package.addfile(item,io.BytesIO(b'x'))
   destination=self.base/('extract-'+str(len(name))+kind)
   with self.assertRaises(u.UpdateError):u.extract(archive,destination)
 def test_valid_archive_checks_every_manifest_entry(self):
  archive=self.base/'valid.tar.gz'
  with tarfile.open(archive,'w:gz') as package:package.add(self.work/'source',arcname='release')
  self.assertEqual(set(u.extract(archive,self.base/'extracted')),set(self.rows))
 def test_versions_follow_numeric_and_prerelease_order(self):
  ordered=['0.8.0-alpha.1','0.8.0-alpha.2','0.8.0-alpha.10','0.8.0-beta.1','0.8.0','0.8.1','0.10.0','1.0.0']
  self.assertEqual(sorted(reversed(ordered),key=u.version_key),ordered)
  for value in ('main','../../oops','1.2','01.2.3','1.2.3-alpha..1','1.2.3-01','1.2.3-alpha.'):
   with self.assertRaises(u.UpdateError):u.version_key(value)
 def release(self,tag,prerelease=False):
  names=['release.json','SHA256SUMS','spoofoogle-'+tag.removeprefix('v')+'.tar.gz']
  return {'tag_name':tag,'prerelease':prerelease,'assets':[{'name':n,'browser_download_url':'https://github.com/'+u.REPOSITORY+'/releases/download/'+tag+'/'+n} for n in names],'body':'Fixture notes'}
 def test_stable_and_prerelease_channels(self):
  with patch.object(u,'download',return_value=json.dumps([self.release('v0.9.0-beta.1',True),self.release('v0.8.1')]).encode()):
   self.assertEqual(u.check(self.project)['release']['version'],'0.8.1')
   self.assertEqual(u.check(self.project,True)['release']['version'],'0.9.0-beta.1')
 def test_missing_assets_and_network_failure_do_not_offer_install(self):
  with patch.object(u,'download',return_value=json.dumps([{'tag_name':'v0.8.1'}]).encode()):
   result=u.check(self.project)
  self.assertEqual(result['release']['error'],'release_assets_missing');self.assertFalse(result['release']['available'])
  with patch.object(u,'download',side_effect=u.UpdateError('network_error')):
   self.assertEqual(u.check(self.project)['release']['error'],'network_error')
 def test_download_sources_cannot_be_arbitrary_lan_or_http(self):
  for url in ('http://github.com/x','https://127.0.0.1/x','https://github.com.evil.example/x','https://user:pass@github.com/x'):
   self.assertFalse(u.allowed_url(url))
  self.assertTrue(u.allowed_url('https://release-assets.githubusercontent.com/asset'))
 def test_request_uses_checked_version_and_fixed_service_only(self):
  for name in ('runner.py','service-installed'):(self.base/name).write_text('fixture')
  release=self.release('v0.8.1')
  with patch.object(u,'download',return_value=json.dumps([release]).encode()):u.check(self.project)
  with patch.object(u,'command') as command:
   with self.assertRaisesRegex(u.UpdateError,'check_required'):u.request_update(self.project,'0.9.0')
   result=u.request_update(self.project,'0.8.1')
   self.assertTrue(result['busy'])
   command.assert_called_once_with('/usr/bin/systemctl','start','--no-block','mini-update.service')
   with self.assertRaisesRegex(u.UpdateError,'update_busy'):u.request_update(self.project,'0.8.1')
 def test_public_status_never_exposes_download_urls_or_credentials(self):
  u.atomic(self.base/'check.json',{'assets':{'secret':'synthetic-secret'},'notes':'public notes','available':True})
  u.atomic(self.base/'installed.json',{'files':{'private':'synthetic'}})
  public=json.dumps(u.public_state(self.project))
  self.assertNotIn('synthetic-secret',public);self.assertNotIn('"files"',public)
 def test_snapshot_does_not_follow_external_symlinks(self):
  external=Path(self.temp.name)/'external';external.mkdir();(external/'secret').write_text('not in backup')
  link=self.project/'runtime/shared-models'
  try:link.symlink_to(external,target_is_directory=True)
  except OSError:self.skipTest('Host cannot create symlinks')
  backup=self.base/'backup-links';u.snapshot(self.project,backup,self.installed)
  self.assertFalse((backup/'data/runtime/shared-models/secret').exists())
  self.assertEqual(u.read(backup/'links.json')[0]['target'],str(external))
 def test_worker_dependency_failure_keeps_services_and_data_untouched(self):
  # Linux flock recovery/worker tests run on the supported Linux hosts.
  if os.name!='posix':return
  request={**self.request,'assets':{}}
  u.atomic(self.base/'request.json',request);u.atomic(self.base/'status.json',{'state':'queued'})
  def fetch(project,request,work):shutil.copytree(self.work/'source',work/'source');return self.rows
  with patch.object(u.os,'geteuid',return_value=1000),patch.object(u,'fetch_release',side_effect=fetch),patch.object(u,'command',side_effect=RuntimeError('pip failed')),patch.object(u,'active_units') as active,patch.object(u.shutil,'disk_usage',return_value=Mock(free=10**12)):
   u.worker(self.project)
  active.assert_not_called();self.assertEqual(u.version(self.project),'0.8.0');self.assertEqual(u.read(self.base/'status.json')['state'],'failed')
 def test_worker_recovers_interrupted_transaction_before_any_new_download(self):
  if os.name!='posix':return
  u.atomic(self.base/'transaction.json',{'phase':'installing','units':[],'backup':'fixture'})
  with patch.object(u,'rollback') as rollback,patch.object(u,'fetch_release') as download:
   u.worker(self.project)
  rollback.assert_called_once();download.assert_not_called()
  self.assertEqual(u.read(self.base/'status.json')['error'],'interrupted_update')

 def test_worker_low_disk_space_never_downloads_or_stops_services(self):
  if os.name!='posix':return
  u.atomic(self.base/'request.json',self.request);u.atomic(self.base/'status.json',{'state':'queued'})
  with patch.object(u.os,'geteuid',return_value=1000),patch.object(u.shutil,'disk_usage',return_value=Mock(free=0)),patch.object(u,'fetch_release') as download,patch.object(u,'active_units') as active:
   u.worker(self.project)
  download.assert_not_called();active.assert_not_called()
  self.assertEqual(u.read(self.base/'status.json')['error'],'disk_space')
 def test_interrupted_download_does_not_leave_ui_busy_or_retry_install(self):
  if os.name!='posix':return
  u.atomic(self.base/'request.json',self.request);u.atomic(self.base/'status.json',{'state':'dependencies'})
  with patch.object(u,'fetch_release') as download:u.worker(self.project)
  download.assert_not_called();self.assertFalse(u.public_state(self.project)['busy'])
  self.assertEqual(u.read(self.base/'status.json')['error'],'interrupted_update')
 def test_recovery_before_boot_does_not_start_or_download_services(self):
  if os.name!='posix':return
  u.atomic(self.base/'transaction.json',{'phase':'installing','units':['mini-panel.service'],'backup':'fixture'})
  with patch.object(u,'active_units',return_value=[]),patch.object(u,'rollback') as rollback,patch.object(u,'fetch_release') as download:
   u.worker(self.project,recover_only=True)
  rollback.assert_called_once();self.assertEqual(rollback.call_args.args[0],self.project);self.assertEqual(rollback.call_args.args[1]['backup'],'fixture');self.assertEqual(rollback.call_args.kwargs,{'restart':False})
  download.assert_not_called()
 def test_failed_boot_recovery_blocks_service_start(self):
  if os.name!='posix':return
  u.atomic(self.base/'transaction.json',{'phase':'installing','units':[],'backup':'fixture'})
  with patch.object(u,'active_units',return_value=[]),patch.object(u,'rollback',side_effect=OSError('backup missing')):
   with self.assertRaisesRegex(u.UpdateError,'rollback_failed'):u.worker(self.project,recover_only=True)
  self.assertEqual(u.read(self.base/'status.json')['error'],'rollback_failed')
 def test_completed_switch_after_power_loss_is_marked_complete(self):
  if os.name!='posix':return
  request={**self.request,'version':'0.8.0'}
  u.atomic(self.base/'request.json',request)
  u.atomic(self.base/'status.json',{'state':'restarting'})
  u.atomic(self.base/'transaction.json',{'phase':'complete','version':'0.8.0','backup':'fixture'})
  u.worker(self.project,recover_only=True)
  self.assertEqual(u.read(self.base/'status.json')['state'],'complete')
 def test_unowned_source_collision_is_not_overwritten(self):
  (self.project/'app/new.py').write_text('# user script')
  with patch.object(u,'active_units') as active:
   with self.assertRaisesRegex(u.UpdateError,'source_data_conflict'):u.apply_release(self.project,self.work,self.rows,self.installed,self.environment,self.request,Mock())
  active.assert_not_called();self.assertEqual((self.project/'app/new.py').read_text(),'# user script')
 def test_incompatible_metadata_or_checksum_fails_before_archive_install(self):
  archive=self.base/'prepared.tar.gz'
  with tarfile.open(archive,'w:gz') as package:package.add(self.work/'source',arcname='release')
  assets={name:'https://github.com/'+u.REPOSITORY+'/releases/download/v0.8.1/'+name for name in ('release.json','SHA256SUMS','spoofoogle-0.8.1.tar.gz')}
  metadata={'version':'0.8.1','updater_protocol':1,'data_schema':2,'service_schema':1,'migrations':[],'python_min':[3,12]}
  raw=json.dumps(metadata).encode()
  checks=(hashlib.sha256(raw).hexdigest()+'  release.json\n'+u.digest(archive)+'  spoofoogle-0.8.1.tar.gz\n').encode()
  def download(url,target=None,limit=0):
   if url.endswith('SHA256SUMS'):return checks
   if url.endswith('release.json'):return raw
   shutil.copyfile(archive,target)
  request={**self.request,'assets':assets}
  with patch.object(u,'download',side_effect=download):
   with self.assertRaisesRegex(u.UpdateError,'incompatible_release'):u.fetch_release(self.project,request,self.work)
  metadata['data_schema']=1;raw=json.dumps(metadata).encode()
  with patch.object(u,'download',side_effect=download):
   with self.assertRaisesRegex(u.UpdateError,'release_checksum'):u.fetch_release(self.project,request,self.work)
 def test_valid_release_download_is_verified_before_use(self):
  archive=self.base/'prepared.tar.gz'
  with tarfile.open(archive,'w:gz') as package:package.add(self.work/'source',arcname='release')
  metadata={'version':'0.8.1','updater_protocol':1,'data_schema':1,'service_schema':1,'migrations':[],'python_min':[3,12]}
  raw=json.dumps(metadata).encode();checks=(hashlib.sha256(raw).hexdigest()+'  release.json\n'+u.digest(archive)+'  spoofoogle-0.8.1.tar.gz\n').encode()
  def download(url,target=None,limit=0):
   if url.endswith('SHA256SUMS'):return checks
   if url.endswith('release.json'):return raw
   shutil.copyfile(archive,target)
  destination=self.base/'download-test';destination.mkdir()
  request={**self.request,'assets':{name:'https://github.com/'+u.REPOSITORY+'/releases/download/v0.8.1/'+name for name in ('release.json','SHA256SUMS','spoofoogle-0.8.1.tar.gz')}}
  with patch.object(u,'download',side_effect=download):rows=u.fetch_release(self.project,request,destination)
  self.assertEqual(set(rows),set(self.rows))

 def test_install_baseline_does_not_claim_user_extensions(self):
  (self.project/'app/custom.py').write_text('# user extension')
  (self.project/'app/settings.json').write_text('{"custom":true}')
  u.record_install(self.project)
  owned=u.read(self.base/'installed.json')['files']
  self.assertNotIn('app/custom.py',owned);self.assertNotIn('app/settings.json',owned)
  self.assertIn('app/panel_server.py',owned)
 def test_install_baseline_refuses_modified_release_files(self):
  (self.project/'app/device_manager.py').write_text('# local edit')
  with self.assertRaisesRegex(u.UpdateError,'local_source_changes'):u.record_install(self.project)

 def test_room_mapping_blocks_application_installation(self):
  u.atomic(self.project/'runtime/local_room_ha.json',{'phase':'applying'})
  with patch.object(u,'command') as command:
   with self.assertRaisesRegex(u.UpdateError,'configuration_busy'):u.request_update(self.project,'0.8.1')
  command.assert_not_called()

 def test_health_requires_ready_and_three_successive_checks(self):
  class Response:
   def __init__(self,value):self.value=value
   def __enter__(self):return io.StringIO(json.dumps(self.value))
   def __exit__(self,*args):pass
  replies=[{'version':'0.8.1','ready':False}]+[{'version':'0.8.1','ready':True}]*3
  with patch.object(u,'systemctl'),patch.object(u.subprocess,'run',return_value=Mock(returncode=0)),patch.object(u.urllib.request,'urlopen',side_effect=[Response(value) for value in replies]) as check,patch.object(u.time,'sleep'):
   u.start_and_check(self.project,['mini-panel.service'],'0.8.1')
  self.assertEqual(check.call_count,4)

 def test_fresh_unconfigured_install_updates_without_creating_user_settings(self):
  from installation_wizard import _load
  root=self.project/'app'
  self.assertFalse(_load(root)['completed'])
  with patch.object(u,'active_units',return_value=['mini-panel.service']),patch.object(u,'systemctl'),patch.object(u,'start_and_check'):
   backup=u.apply_release(self.project,self.work,self.rows,self.installed,self.environment,self.request,Mock())
  self.assertEqual(u.version(self.project),'0.8.1')
  self.assertFalse(_load(root)['completed']);self.assertEqual(_load(root)['step'],'google_home')
  self.assertEqual(_load(root)['selected'],[])
  for name in ('app/assistant_backend.json','app/mcp_settings.json','runtime/installation_wizard.json','runtime/device_profiles'):
   self.assertFalse((self.project/name).exists(),name)
  self.assertTrue((self.base/backup/'complete').is_file());u.verify_install(self.project)

 def test_failed_release_restores_legacy_speech_storage_after_startup_migration(self):
  from speaker_settings import _migrate_speech_storage
  root=self.project/'app';base=self.project/'runtime/speaker_defaults/app'
  base.mkdir(parents=True)
  original={'whisper_language':'en','conversation_end_phrases':['synthetic shared ending']}
  u.atomic(base/'speech_preferences.json',original)
  override=self.project/'runtime/speaker_preferences/primary.json'
  u.atomic(override,{'speech':{'conversation_end_phrases':['synthetic private ending']}})
  originals={p:p.read_bytes() for p in (base/'speech_preferences.json',override)}
  def health(project,units,version):
   if version=='0.8.1':
    _migrate_speech_storage(root,base)
    self.assertNotIn('conversation_end_phrases',u.read(base/'speech_preferences.json'))
    self.assertNotIn('conversation_end_phrases',u.read(override)['speech'])
    raise u.UpdateError('health_check_failed')
  with patch.object(u,'active_units',return_value=['mini-panel.service']),patch.object(u,'systemctl'),patch.object(u,'start_and_check',side_effect=health):
   with self.assertRaisesRegex(u.UpdateError,'health_check_failed'):
    u.apply_release(self.project,self.work,self.rows,self.installed,self.environment,self.request,Mock())
  for path,raw in originals.items():self.assertEqual(path.read_bytes(),raw)
  u.verify_install(self.project)

 def test_failed_release_quarantines_new_configuration_without_losing_its_bytes(self):
  values=self.private_data();new=self.project/'app/new_user_setting.json'
  def health(project,units,version):
   if version=='0.8.1':
    u.atomic(new,{'new_schema':99})
    raise u.UpdateError('health_check_failed')
  with patch.object(u,'active_units',return_value=['mini-panel.service']),patch.object(u,'systemctl'),patch.object(u,'start_and_check',side_effect=health):
   with self.assertRaisesRegex(u.UpdateError,'health_check_failed'):
    u.apply_release(self.project,self.work,self.rows,self.installed,self.environment,self.request,Mock())
  self.assertFalse(new.exists())
  journal=u.read(self.base/'transaction.json');backup=self.base/journal['backup']
  self.assertEqual(u.read(self.retained(backup,'app/new_user_setting.json')),{'new_schema':99})
  self.assertTrue(any(row['path']=='app/new_user_setting.json' for row in u.read(backup/'quarantine.json',[])))
  for name,data in values.items():self.assertEqual((self.project/name).read_bytes(),data)
  self.assertEqual(u.version(self.project),'0.8.0');u.verify_install(self.project)

 def test_rollback_quarantine_is_repeatable_and_never_follows_new_symlinks(self):
  backup=self.base/'repeat-backup';u.snapshot(self.project,backup,self.installed)
  external=self.project.parent/'outside.json';external.write_text('external must remain')
  linked=self.project/'app/new-link.json';linked.symlink_to(external)
  regular=self.project/'runtime/new-config.json';u.atomic(regular,{'new':True})
  u.restore_data(self.project,backup)
  self.assertFalse(linked.is_symlink());self.assertFalse(regular.exists())
  retained=self.retained(backup,'app/new-link.json')
  self.assertTrue(retained.is_symlink());self.assertEqual(retained.resolve(),external)
  self.assertEqual(external.read_text(),'external must remain')
  u.restore_data(self.project,backup)
  self.assertEqual(external.read_text(),'external must remain');u.verify_install(self.project)

 def test_known_source_files_are_not_quarantined_as_new_data(self):
  backup=self.base/'code-backup';u.snapshot(self.project,backup,self.installed)
  new=self.project/'app/new.py';new.write_text('# new source')
  u.restore_data(self.project,backup,owned={'app/new.py'})
  self.assertTrue(new.exists());self.assertFalse((backup/'rollback-new-data/app/new.py').exists())

 def retained(self,backup,name):
  row=next(row for row in reversed(u.read(backup/'quarantine.json',[])) if row['path']==name)
  return backup/row['retained_as']

 def test_rollback_restores_changed_symlink_target_and_retains_replacement_link(self):
  first=self.project.parent/'original.json';second=self.project.parent/'replacement.json'
  first.write_text('original external data');second.write_text('replacement external data')
  link=self.project/'app/shared.json';link.symlink_to(first)
  backup=self.base/'changed-target';u.snapshot(self.project,backup,self.installed)
  link.unlink();link.symlink_to(second)
  u.restore_data(self.project,backup)
  self.assertEqual(link.resolve(),first)
  self.assertEqual(self.retained(backup,'app/shared.json').resolve(),second)
  self.assertEqual(first.read_text(),'original external data');self.assertEqual(second.read_text(),'replacement external data')
  u.restore_data(self.project,backup);self.assertEqual(link.resolve(),first)

 def test_rollback_restores_link_replaced_by_a_regular_file(self):
  external=self.project.parent/'external.json';external.write_text('external unchanged')
  link=self.project/'app/shared.json';link.symlink_to(external)
  backup=self.base/'link-to-file';u.snapshot(self.project,backup,self.installed)
  link.unlink();link.write_text('new version data')
  u.restore_data(self.project,backup)
  self.assertTrue(link.is_symlink());self.assertEqual(link.resolve(),external)
  self.assertEqual(self.retained(backup,'app/shared.json').read_text(),'new version data')
  self.assertEqual(external.read_text(),'external unchanged')

 def test_rollback_restores_directory_link_replaced_by_directory(self):
  external=self.project.parent/'external-dir';external.mkdir();(external/'data.json').write_text('external unchanged')
  link=self.project/'app/shared-dir';link.symlink_to(external,target_is_directory=True)
  backup=self.base/'link-to-dir';u.snapshot(self.project,backup,self.installed)
  link.unlink();link.mkdir();(link/'new.json').write_text('new version data')
  u.restore_data(self.project,backup)
  self.assertTrue(link.is_symlink());self.assertEqual(link.resolve(),external)
  self.assertEqual(self.retained(backup,'app/shared-dir/new.json').read_text(),'new version data')
  self.assertEqual((external/'data.json').read_text(),'external unchanged')

 def test_rollback_restores_regular_file_replaced_by_directory(self):
  original=self.project/'app/config.json';original.write_text('old data')
  backup=self.base/'file-to-dir';u.snapshot(self.project,backup,self.installed)
  original.unlink();original.mkdir();(original/'new.json').write_text('new data')
  u.restore_data(self.project,backup)
  self.assertEqual(original.read_text(),'old data')
  self.assertEqual(self.retained(backup,'app/config.json/new.json').read_text(),'new data')

 def test_rollback_does_not_follow_new_parent_symlinks(self):
  directory=self.project/'app/folder';directory.mkdir();(directory/'config.json').write_text('old config')
  backup=self.base/'parent-link';u.snapshot(self.project,backup,self.installed)
  (directory/'config.json').unlink();directory.rmdir()
  external=self.project.parent/'external-dir';external.mkdir();(external/'config.json').write_text('external must remain')
  directory.symlink_to(external,target_is_directory=True)
  u.restore_data(self.project,backup)
  self.assertFalse(directory.is_symlink());self.assertEqual((directory/'config.json').read_text(),'old config')
  self.assertEqual((external/'config.json').read_text(),'external must remain')

 def test_repeated_quarantine_cannot_write_through_a_retained_symlink(self):
  backup=self.base/'safe-quarantine';u.snapshot(self.project,backup,self.installed)
  external=self.project.parent/'external-dir';external.mkdir()
  link=self.project/'app/new-dir';link.symlink_to(external,target_is_directory=True)
  u.restore_data(self.project,backup)
  link.mkdir();(link/'new.json').write_text('new file after retry')
  u.restore_data(self.project,backup)
  self.assertFalse((external/'new.json').exists())
  self.assertEqual(self.retained(backup,'app/new-dir/new.json').read_text(),'new file after retry')
