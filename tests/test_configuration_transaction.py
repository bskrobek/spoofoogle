"""Failed settings changes restore old values and recover before initialization."""
import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from panel_data import atomic_json,read_json
import configuration_transaction as tx
import speaker_settings as settings

class ConfigurationTransactionTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.project=Path(self.temp.name);self.first=self.project/'app/settings.json'
  atomic_json(self.first,{'before':True})
 def test_success_and_failure_preserve_exact_original_bytes(self):
  original=self.first.read_bytes()
  with self.assertRaises(RuntimeError):
   with tx.transaction(self.project,[self.first]):
    atomic_json(self.first,{'after':True});raise RuntimeError('synthetic')
  self.assertEqual(self.first.read_bytes(),original)
  with tx.transaction(self.project,[self.first]):atomic_json(self.first,{'committed':True})
  self.assertEqual(read_json(self.first,{}),{'committed':True})
  self.assertFalse(tx._journal(self.project).exists())
 def test_new_files_are_removed_and_symlinks_are_restored_without_following_them(self):
  new=self.project/'runtime/new.json';link=self.project/'app/linked.json'
  link.symlink_to(self.first);original=self.first.read_bytes()
  with self.assertRaises(RuntimeError):
   with tx.transaction(self.project,[new,link]):
    atomic_json(new,{'new':True});atomic_json(link,{'replaced':True})
    raise RuntimeError('synthetic')
  self.assertFalse(new.exists());self.assertTrue(link.is_symlink())
  self.assertEqual(link.resolve(),self.first);self.assertEqual(self.first.read_bytes(),original)
 def test_incomplete_rollback_retains_journal_and_next_start_recovers(self):
  original=self.first.read_bytes()
  with patch.object(tx,'_restore',side_effect=OSError('synthetic interrupted recovery')):
   with self.assertRaises(OSError):
    with tx.transaction(self.project,[self.first]):
     atomic_json(self.first,{'after':True});raise RuntimeError('synthetic')
  self.assertTrue(tx._journal(self.project).exists())
  tx.recover(self.project)
  self.assertEqual(self.first.read_bytes(),original);self.assertFalse(tx._journal(self.project).exists())
 def test_complete_journal_does_not_restore_old_values(self):
  with tx.transaction(self.project,[self.first]):atomic_json(self.first,{'committed':True})
  manifest=next((self.project/'runtime/settings_backups').glob('*/manifest.json'))
  tx.atomic(tx._journal(self.project),{**read_json(manifest,{}),'phase':'complete'})
  tx.recover(self.project);self.assertEqual(read_json(self.first,{}),{'committed':True})
 def test_backup_failure_precedes_changes(self):
  original=self.first.read_bytes()
  with patch.object(tx,'copy_file',side_effect=OSError('synthetic disk error')):
   with self.assertRaises(OSError):
    with tx.transaction(self.project,[self.first]):self.fail('Must not begin writing')
  self.assertEqual(self.first.read_bytes(),original)
 def test_outside_parent_is_rejected(self):
  with self.assertRaises(ValueError):
   with tx.transaction(self.project,[self.project/'../escaped.json']):self.fail('Unsafe path')

 def test_cleanup_error_after_commit_is_deferred_without_a_false_failure(self):
  unlink=Path.unlink
  def fail_journal(path,*args,**kwargs):
   if path==tx._journal(self.project):raise OSError('synthetic completed journal cleanup')
   return unlink(path,*args,**kwargs)
  with patch.object(Path,'unlink',fail_journal):
   with tx.transaction(self.project,[self.first]):atomic_json(self.first,{'committed':True})
   self.assertEqual(read_json(tx._journal(self.project),{})['phase'],'complete')
   tx.recover(self.project)
   self.assertEqual(read_json(self.first,{}),{'committed':True})
  tx.recover(self.project);self.assertFalse(tx._journal(self.project).exists())

class SharedConfigurationSaveTests(unittest.TestCase):
 def setUp(self):
  from test_multi_speaker import MultiSpeakerTests
  self.fixture=MultiSpeakerTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
  self.root=self.fixture.root;settings.initialize(self.root)
  for profile in self.fixture.devices:settings.config_root(self.root,profile['key'],profile=profile)
 def state(self):
  files=settings._save_paths(self.root,settings._save_keys(self.root,'all'))
  return {str(path):('link',os.readlink(path)) if path.is_symlink() else ('file',path.read_bytes()) if path.is_file() else ('missing',None) for path in files}
 def test_invalid_merge_is_rejected_before_first_configuration_write(self):
  key=self.fixture.devices[0]['key']
  atomic_json(settings._preferences(self.root,key),{'speech':{'piper_voice':'pl_PL-gosia-medium'}})
  settings._materialize(self.root,key);before=self.state()
  with patch('voice_catalog.voice_info',return_value={}),patch('voice_catalog.verify_model'):
   with self.assertRaises(ValueError):settings.save(self.root,'all',{'speech':{'speech_language':'en','piper_voice':'en_US-lessac-medium'}})
  self.assertEqual(self.state(),before)
 def test_failure_after_writes_restores_defaults_and_all_materialized_files(self):
  before=self.state();write=settings._write;calls=[]
  def fail_once(path,value):
   calls.append(path)
   if len(calls)==3:raise OSError('synthetic partial write')
   return write(path,value)
  with patch.object(settings,'_write',side_effect=fail_once):
   with self.assertRaises(OSError):settings.save(self.root,'all',{'agent':{'reply_style':'normal'}})
  self.assertEqual(self.state(),before)
 def test_failed_readback_also_rolls_back_all_changed_files(self):
  before=self.state()
  with patch.object(settings,'_assert_readback',side_effect=RuntimeError('synthetic readback')):
   with self.assertRaises(RuntimeError):settings.save(self.root,'all',{'agent':{'reply_style':'normal'}})
  self.assertEqual(self.state(),before)
 def test_audit_error_does_not_report_committed_configuration_as_failure(self):
  write=settings.atomic_json
  def audit_error(path,value):
   if Path(path).name=='configuration_changes.json':raise OSError('synthetic audit error')
   return write(path,value)
  with patch.object(settings,'atomic_json',side_effect=audit_error):
   result=settings.save(self.root,'all',{'agent':{'reply_style':'normal'}})
  self.assertEqual(result['agent']['reply_style'],'normal')
