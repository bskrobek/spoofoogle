"""Storage migration from legacy conversation endings to language-scoped commands."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from panel_data import atomic_json
from speech_preferences import upgrade,validate,load
from local_voice_commands import for_root,matches
from speaker_settings import initialize,_migrate_speech_storage

class EndingMigrationTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.project=Path(self.temp.name);self.root=self.project/'app';self.root.mkdir()
 def put(self,path,value):
  atomic_json(path,value);return path
 def read(self,path):return json.loads(path.read_text(encoding='utf-8-sig'))
 def test_custom_values_move_without_mutating_input_and_keep_other_profiles(self):
  old={'whisper_language':'en','conversation_end_phrases':['bye house'],'voice_command_profiles':{'en':{'phrases':{'ha_sync':['refresh house']}},'pl':{'phrases':{'timer_list':['timers please']}}}}
  before=copy.deepcopy(old);new=validate(old)
  self.assertEqual(old,before);self.assertNotIn('conversation_end_phrases',new)
  self.assertEqual(new['voice_command_profiles']['en']['phrases']['conversation_end'],['bye house'])
  self.assertEqual(new['voice_command_profiles']['en']['phrases']['ha_sync'],['refresh house'])
  self.assertEqual(new['voice_command_profiles']['pl']['phrases'],old['voice_command_profiles']['pl']['phrases'])
  self.assertEqual(upgrade(new),new)
 def test_explicit_new_empty_or_custom_endings_win_over_legacy(self):
  for endings in ([],['new ending']):
   old={'whisper_language':'en','conversation_end_phrases':['old ending'],'voice_command_profiles':{'en':{'phrases':{'conversation_end':endings}}}}
   new=validate(old)
   self.assertEqual(new['voice_command_profiles']['en']['phrases']['conversation_end'],endings)
   self.assertNotIn('conversation_end_phrases',new)
 def test_old_factory_lists_do_not_become_custom_language_overrides(self):
  source=Path(__file__).resolve().parents[1]/'app/assets/speech_compat/legacy_endings.json'
  for phrases in self.read(source)['factory_lists']:
   new=validate({'whisper_language':'pl','conversation_end_phrases':phrases})
   self.assertEqual(new['voice_command_profiles'],{})
 def test_legacy_maximum_of_80_custom_endings_is_preserved(self):
  rows=['bye '+str(n) for n in range(80)]
  new=validate({'whisper_language':'en','conversation_end_phrases':rows})
  self.assertEqual(new['voice_command_profiles']['en']['phrases']['conversation_end'],rows)
 def test_initialization_persists_backup_and_is_idempotent_with_working_runtime(self):
  path=self.put(self.root/'speech_preferences.json',{'whisper_language':'en','conversation_end_phrases':['bye house'],'whisper_beam_size':5})
  original=path.read_bytes();base=initialize(self.root)
  self.assertNotIn('conversation_end_phrases',self.read(base/'speech_preferences.json'))
  self.assertNotIn('conversation_end_phrases',self.read(path))
  self.assertTrue(matches(self.root,'conversation_end','Bye house!'))
  self.assertFalse(matches(self.root,'conversation_end','stop'))
  self.assertEqual(load(self.root)['whisper_beam_size'],5)
  backups=list((self.project/'runtime/config_migrations').iterdir());self.assertEqual(len(backups),1)
  self.assertEqual((backups[0]/'runtime/speaker_defaults/app/speech_preferences.json').read_bytes(),original)
  initialize(self.root)
  self.assertEqual(list((self.project/'runtime/config_migrations').iterdir()),backups)
 def test_override_uses_inherited_recognition_language_and_preserves_timer_settings(self):
  base=self.project/'runtime/speaker_defaults/app';base.mkdir(parents=True)
  self.put(base/'speech_preferences.json',{'whisper_language':'en','conversation_end_phrases':['stop','thank you','thanks','that is all']})
  path=self.put(self.project/'runtime/speaker_preferences/primary.json',{'name':'Synthetic','speech':{'conversation_end_phrases':['done here'],'voice_command_profiles':{'en':{'phrases':{'timer_list':['countdowns please']}}}},'local_first':True})
  _migrate_speech_storage(self.root,base)
  new=self.read(path);self.assertNotIn('conversation_end_phrases',new['speech'])
  self.assertEqual(new['speech']['voice_command_profiles']['en']['phrases'],{'timer_list':['countdowns please'],'conversation_end':['done here']})
  self.assertEqual(new['name'],'Synthetic');self.assertTrue(new['local_first'])
 def test_materialized_configs_and_defaults_migrate_independently(self):
  base=self.project/'runtime/speaker_defaults/app';base.mkdir(parents=True)
  self.put(base/'speech_preferences.json',{'whisper_language':'en','conversation_end_phrases':['done shared']})
  path=self.put(self.project/'runtime/speaker_configs/primary/app/speech_preferences.json',{'whisper_language':'pl','conversation_end_phrases':['done device']})
  _migrate_speech_storage(self.root,base)
  self.assertEqual(self.read(path)['voice_command_profiles']['pl']['phrases']['conversation_end'],['done device'])
  self.assertEqual(self.read(base/'speech_preferences.json')['voice_command_profiles']['en']['phrases']['conversation_end'],['done shared'])
 def test_invalid_legacy_data_is_rejected_before_any_file_is_changed(self):
  base=self.project/'runtime/speaker_defaults/app';base.mkdir(parents=True)
  first=self.put(base/'speech_preferences.json',{'conversation_end_phrases':['done shared']})
  second=self.put(self.project/'runtime/speaker_preferences/primary.json',{'speech':{'conversation_end_phrases':'invalid'}})
  before=[first.read_bytes(),second.read_bytes()]
  with self.assertRaises(ValueError):_migrate_speech_storage(self.root,base)
  self.assertEqual([first.read_bytes(),second.read_bytes()],before)
  self.assertFalse((self.project/'runtime/config_migrations').exists())
 def test_failed_write_restores_all_originals(self):
  base=self.project/'runtime/speaker_defaults/app';base.mkdir(parents=True)
  first=self.put(base/'speech_preferences.json',{'conversation_end_phrases':['done shared']})
  second=self.put(self.project/'runtime/speaker_preferences/primary.json',{'speech':{'conversation_end_phrases':['done private']}})
  before=[self.read(first),self.read(second)];calls=[]
  def fail_once(path,value):
   calls.append(path)
   if len(calls)==2:raise OSError('synthetic disk error')
   atomic_json(path,value)
  with patch('speaker_settings.atomic_json',side_effect=fail_once):
   with self.assertRaises(OSError):_migrate_speech_storage(self.root,base)
  self.assertEqual([self.read(first),self.read(second)],before)
 def test_installer_no_longer_writes_legacy_field(self):
  from speech_languages import installation_preferences
  for language in ('pl','en','de'):
   value=installation_preferences(language)
   self.assertNotIn('conversation_end_phrases',value)
   self.assertNotIn('conversation_end_phrases',validate(value))

 def test_shared_defaults_are_converted_last_for_safe_resumption(self):
  base=self.project/'runtime/speaker_defaults/app';base.mkdir(parents=True)
  self.put(base/'speech_preferences.json',{'whisper_language':'en','conversation_end_phrases':['shared ending']})
  path=self.put(self.project/'runtime/speaker_preferences/primary.json',{'speech':{'conversation_end_phrases':['private ending']}})
  calls=[]
  def record(path,value):
   calls.append(path);atomic_json(path,value)
  with patch('speaker_settings.atomic_json',side_effect=record):_migrate_speech_storage(self.root,base)
  self.assertEqual(calls[-1],base/'speech_preferences.json')
  self.assertEqual(self.read(path)['speech']['voice_command_profiles']['en']['phrases']['conversation_end'],['private ending'])
