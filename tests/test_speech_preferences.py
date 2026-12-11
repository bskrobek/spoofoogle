import copy,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import speech_preferences as prefs
import voice_catalog,panel_areas
from panel_data import save_settings

class SpeechPreferenceTests(unittest.TestCase):
 def test_original_vocabulary_and_aliases_are_preserved(self):
  with tempfile.TemporaryDirectory() as d:
   data=prefs.load(d)
   self.assertIn('Włącz światła w gabinecie.',data['whisper_prompt'])
   self.assertEqual(data['room_aliases']['office'],['gabinet','gabinec','biur'])
   self.assertEqual(data['piper_voice'],'pl_PL-gosia-medium')
 def test_invalid_voice_speed_or_vocabulary_is_rejected(self):
  for data in [{'piper_voice':'../../secret'},{'piper_speed':True},{'piper_speed':5},
               {'whisper_prompt':''},{'whisper_prompt':'x'*2001},{'room_aliases':{'office':'not-list'}}]:
   with self.assertRaises(ValueError):prefs.validate(data)
 def test_speech_updates_preserve_other_fields_and_reject_uninstalled_voice(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir()
   save_settings({'speech':{'whisper_prompt':'Test pomieszczeń.'}},root)
   self.assertEqual(prefs.load(root)['whisper_prompt'],'Test pomieszczeń.')
   self.assertEqual(prefs.load(root)['piper_voice'],'pl_PL-gosia-medium')
   with self.assertRaises(ValueError):save_settings({'speech':{'piper_voice':'pl_PL-darkman-medium'}},root)
   self.assertEqual(prefs.load(root)['piper_voice'],'pl_PL-gosia-medium')
 def test_download_job_uses_allowlisted_helper_and_reports_failure(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir()
   (root/'piper_catalog.json').write_text(json.dumps({'voices':[{'id':'pl_PL-gosia-medium'}]}))
   def thread(target,name,daemon=True):return SimpleNamespace(start=target)
   with patch.object(voice_catalog,'_JOB',{'status':'idle'}),patch.object(voice_catalog.subprocess,'run') as call,patch.object(voice_catalog.threading,'Thread',side_effect=thread):
    with self.assertRaises(ValueError):voice_catalog.start_download('../../bad',root)
    call.assert_not_called()
    result=voice_catalog.start_download('pl_PL-gosia-medium',root)
    self.assertEqual(result['status'],'ready')
    command=call.call_args.args[0]
    self.assertTrue(command[1].endswith('speech_models.py'))
    self.assertEqual(command[-2:],['--piper','pl_PL-gosia-medium'])
    call.side_effect=RuntimeError('network failure')
    result=voice_catalog.start_download('pl_PL-gosia-medium',root)
    self.assertEqual(result['status'],'error')
    self.assertFalse(voice_catalog.installed('pl_PL-gosia-medium',root))
 def test_area_edit_changes_only_aliases_and_verifies_result(self):
  before=[{'id':'office','name':'Office','aliases':['gabinet']}]
  after=[{'id':'office','name':'Office','aliases':['gabinet','biuro']}]
  with tempfile.TemporaryDirectory() as d,patch.object(panel_areas,'client_ready',return_value='client'),patch.object(panel_areas,'areas',side_effect=[before,after]),patch.object(panel_areas,'tool') as tool:
   result=panel_areas.save_aliases('office',['gabinet','biuro'],d,expected=['gabinet'])
   tool.assert_called_once_with('client','ha_set_area_or_floor',{'kind':'area','id':'office','aliases':['gabinet','biuro']})
   self.assertTrue(result['changed'])
   self.assertEqual(json.loads((Path(d)/'area_aliases_previous.json').read_text())['area']['aliases'],['gabinet'])
 def test_unchanged_and_stale_area_aliases_never_write(self):
  before=[{'id':'office','name':'Office','aliases':['gabinet']}]
  with patch.object(panel_areas,'client_ready',return_value='client'),patch.object(panel_areas,'areas',return_value=before),patch.object(panel_areas,'tool') as tool:
   result=panel_areas.save_aliases('office',['gabinet'],expected=['gabinet'])
   self.assertFalse(result['changed']);tool.assert_not_called()
   with self.assertRaises(ValueError):panel_areas.save_aliases('office',['biuro'],expected=['old'])
   tool.assert_not_called()


 def test_factory_hint_follows_recognition_language_without_changing_voice(self):
  from speech_languages import PROFILES
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir()
   save_settings({'speech':{'whisper_language':'en','whisper_prompt':PROFILES['en']['prompt']}},root)
   result=save_settings({'speech':{'whisper_language':'pl','whisper_prompt':PROFILES['en']['prompt']}},root)
   self.assertEqual(result['speech']['whisper_prompt'],PROFILES['pl']['prompt'])
   self.assertEqual(result['speech']['piper_voice'],'pl_PL-gosia-medium')

 def test_existing_factory_hint_mismatch_is_repaired_on_language_save(self):
  from speech_languages import PROFILES
  old={**prefs.DEFAULTS,'whisper_language':'pl','whisper_prompt':PROFILES['en']['prompt']}
  self.assertEqual(prefs.align_default_prompt(old,{'whisper_language':'pl'})['whisper_prompt'],PROFILES['pl']['prompt'])

 def test_custom_hint_and_explicit_new_hint_are_not_replaced(self):
  from speech_languages import PROFILES
  custom='Lamp names: desk and stairs.'
  self.assertEqual(prefs.align_default_prompt({'whisper_prompt':custom},{'whisper_language':'pl'}),{'whisper_language':'pl'})
  explicit={'whisper_language':'pl','whisper_prompt':custom}
  self.assertEqual(prefs.align_default_prompt({'whisper_prompt':PROFILES['en']['prompt']},explicit),explicit)

 def test_auto_and_non_language_edits_preserve_hints(self):
  from speech_languages import PROFILES
  old={'whisper_prompt':PROFILES['en']['prompt']}
  self.assertEqual(prefs.align_default_prompt(old,{'whisper_language':'auto'}),{'whisper_language':'auto'})
  self.assertEqual(prefs.align_default_prompt(old,{'whisper_beam_size':5}),{'whisper_beam_size':5})
