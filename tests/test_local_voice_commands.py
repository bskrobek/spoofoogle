import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from panel_data import atomic_json
from speech_preferences import load,validate
from local_voice_commands import for_root,validate_profiles,matches
from mini_timers import parse,command_for,Store
from ha_catalog_sync import handle as sync_command

class VoiceCommandProfileTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'app';self.root.mkdir()
 def settings(self,language='en',phrases=None,use_defaults=True,**extra):
  value={'whisper_language':language}
  if phrases is not None:value['voice_command_profiles']={language:{'phrases':phrases,'use_defaults':use_defaults,**extra}}
  atomic_json(self.root/'speech_preferences.json',value)
 def test_command_defaults_follow_whisper_not_piper_response_language(self):
  self.settings('en')
  self.assertEqual(load(self.root)['speech_language'],'pl')
  self.assertEqual(parse('set a timer for two minutes',self.root)[1]['seconds'],120)
  self.assertIsNone(parse('ustaw timer na dwie minuty',self.root))
  self.settings('pl')
  self.assertEqual(parse('ustaw timer na dwie minuty',self.root)[1]['seconds'],120)
  self.assertIsNone(parse('set a timer for two minutes',self.root))
 def test_auto_uses_english_defaults(self):
  for language in ('auto',):
   self.settings(language);self.assertEqual(for_root(self.root)['base_language'],'en')
   self.assertEqual(parse('silence the timer',self.root),('silence',{}))
   self.assertIsNone(parse('wycisz timer',self.root))
 def test_custom_templates_support_other_languages_units_numbers_and_names(self):
  self.settings('de',{'timer_create':['wecker {duration} namens {name}']},units={'minutes':['takte']},numbers={'paar':2})
  result=command_for('Wecker paar Takte namens Tee!',self.root)
  self.assertEqual(result,('create',{'seconds':120,'name':'tee'}))
  self.assertEqual(parse('stelle einen timer auf 3 minuten',self.root)[1]['seconds'],180)
 def test_non_latin_custom_phrases_are_not_discarded(self):
  self.settings('de',{'timer_create':['таймер {duration}'],'ha_sync_status':['проверить устройства']},units={'minutes':['минуты']})
  self.assertEqual(parse('Таймер 2 минуты',self.root),('create',{'seconds':120,'name':''}))
  self.assertTrue(matches(self.root,'ha_sync_status','Проверить устройства!'))
 def test_templates_match_complete_utterances_and_never_execute_regex(self):
  self.settings('en',{'timer_create':['tea {duration}']})
  for text in ('do not tea 2 minutes','tea 2 minutes and turn on the light','explain tea 2 minutes','tea zero minutes','tea 999999999 seconds'):
   self.assertIsNone(parse(text,self.root)) if not text.startswith('tea ') else self.assertEqual(parse(text,self.root)[0],'invalid')
 def test_disabling_defaults_does_not_remove_custom_phrases(self):
  self.settings('en',{'timer_silence':['quiet now'],'conversation_end':['bye robot']},False)
  self.assertEqual(parse('quiet now',self.root),('silence',{}))
  self.assertIsNone(parse('mute timer',self.root));self.assertFalse(matches(self.root,'conversation_end','stop'))
  self.assertIn('bye robot',for_root(self.root)['phrases']['conversation_end'])
 def test_different_recognition_profiles_survive_language_switches(self):
  profiles={'pl':{'phrases':{'timer_list':['stan minutników']}},'en':{'phrases':{'timer_list':['countdowns please']}}}
  atomic_json(self.root/'speech_preferences.json',{'whisper_language':'pl','voice_command_profiles':profiles})
  self.assertEqual(parse('stan minutników',self.root),('list',{}));self.assertIsNone(parse('countdowns please',self.root))
  atomic_json(self.root/'speech_preferences.json',{'whisper_language':'en','voice_command_profiles':profiles})
  self.assertEqual(parse('countdowns please',self.root),('list',{}));self.assertIsNone(parse('stan minutników',self.root))
 def test_custom_ending_phrases_from_previous_settings_are_preserved(self):
  atomic_json(self.root/'speech_preferences.json',{'whisper_language':'pl','conversation_end_phrases':['mój własny koniec'],'voice_command_profiles':{'pl':{'phrases':{'ha_sync':['aktualizuj dom']}}}})
  self.assertIn('mój własny koniec',for_root(self.root)['phrases']['conversation_end'])
  self.assertTrue(matches(self.root,'conversation_end','Mój własny koniec.'))
 def test_default_ending_phrases_follow_input_language_without_overwriting_raw_data(self):
  raw={'whisper_language':'pl','conversation_end_phrases':['stop','thank you','thanks','that is all']}
  atomic_json(self.root/'speech_preferences.json',raw)
  self.assertTrue(matches(self.root,'conversation_end','dziękuję'));self.assertFalse(matches(self.root,'conversation_end','thank you'))
  self.assertEqual(json.loads((self.root/'speech_preferences.json').read_text()),raw)
 def test_sync_custom_phrase_is_exact_and_status_never_launches_refresh(self):
  self.settings('en',{'ha_sync':['update my house'],'ha_sync_status':['how is the catalog']})
  with patch('ha_catalog_sync.request_sync',return_value={'state':'ready'}) as start,patch('ha_catalog_sync.status',return_value={'state':'idle'}):
   self.assertIsNotNone(sync_command('update my house',self.root));start.assert_called_once()
   self.assertIsNone(sync_command('do not update my house',self.root))
   self.assertIsNotNone(sync_command('how is the catalog',self.root));start.assert_called_once()
 def test_custom_duration_clarification_is_scoped_and_expires(self):
  self.settings('de',{'timer_create':['wecker {duration}']},units={'minutes':['takte']},numbers={'paar':2})
  self.assertEqual(command_for('wecker irgendwann',self.root,now=100)[0],'invalid')
  self.assertEqual(command_for('paar takte',self.root,now=101)[1]['seconds'],120)
  self.assertIsNone(command_for('paar takte',self.root,now=102))
 def test_profiles_cannot_leak_to_another_speaker_root(self):
  self.settings('en',{'timer_list':['my countdowns']})
  other=self.root.parent/'other/app';other.mkdir(parents=True)
  self.assertEqual(parse('my countdowns',self.root),('list',{}));self.assertIsNone(parse('my countdowns',other))
 def test_literal_placeholder_like_word_is_not_a_wildcard(self):
  self.settings('en',{'ha_sync':['durationplaceholder']})
  self.assertTrue(matches(self.root,'ha_sync','durationplaceholder'));self.assertFalse(matches(self.root,'ha_sync','anything else'))
 def test_invalid_profiles_and_conflicting_actions_are_rejected(self):
  bad=[{'phrases':{'unknown':['hello']}},{'use_defaults':'true'},{'phrases':{'timer_create':['tea']}},{'phrases':{'timer_create':['{duration}']}},{'phrases':{'timer_create':['tea {duration} {duration}']}},{'phrases':{'ha_sync':['go {name}']}},{'phrases':{'ha_sync':['go'],'timer_list':['go']}},{'phrases':{'timer_cancel':['stop']}},{'phrases':{'timer_cancel':['sync {name}']}},{'units':{'minutes':['two words']}},{'numbers':{'pair':True}},{'phrases':{'ha_sync':['x'*161]}}]
  for item in bad:
   with self.subTest(item=item),self.assertRaises(ValueError):validate_profiles({'en':item})
 def test_unit_and_number_aliases_cannot_silently_change_existing_durations(self):
  for item in ({'units':{'seconds':['minutes']}},{'units':{'minutes':['2']}},{'numbers':{'two':3}},{'numbers':{'and':2}},{'use_defaults':False,'phrases':{'timer_cancel':['drop {name}'],'ha_sync':['drop devices']}}):
   with self.subTest(item=item),self.assertRaises(ValueError):validate_profiles({'en':item})
 def test_single_action_can_replace_defaults_without_disabling_other_commands(self):
  self.settings('en',{'timer_list':['my countdowns']},replace_actions=['timer_list'])
  self.assertEqual(parse('my countdowns',self.root),('list',{}));self.assertIsNone(parse('list timers',self.root))
  self.assertEqual(parse('set a timer for two minutes',self.root)[1]['seconds'],120)
 def test_old_custom_endings_are_visible_and_editable_without_disabling_timers(self):
  atomic_json(self.root/'speech_preferences.json',{'whisper_language':'pl','conversation_end_phrases':['mój własny koniec']})
  current=for_root(self.root)
  self.assertEqual(current['custom']['conversation_end'],['mój własny koniec']);self.assertIn('conversation_end',current['replace_actions'])
  self.settings('pl',{'conversation_end':[]})
  self.assertFalse(matches(self.root,'conversation_end','mój własny koniec'));self.assertTrue(matches(self.root,'conversation_end','dziękuję'))
 def test_unit_and_number_defaults_follow_the_recognition_profile(self):
  self.settings('pl');pl=for_root(self.root)
  self.assertIn('sekundę',pl['units']['seconds']);self.assertEqual(pl['numbers']['dwa'],2)
  self.settings('en');en=for_root(self.root)
  self.assertEqual(en['units']['minutes'],['minute','minutes']);self.assertEqual(en['numbers']['two'],2)
  self.assertNotIn('dwa',en['numbers']);self.assertNotIn('minuty',en['units']['minutes'])
  self.settings('de');de=for_root(self.root)
  self.assertIn('Minuten',de['units']['minutes']);self.assertEqual(de['numbers']['zwei'],2)
  self.assertNotEqual(de['units'],en['units'])
 def test_replacing_one_unit_group_removes_its_old_spellings_only(self):
  self.settings('en',{},units={'minutes':['ticks']},replace_units=['minutes'])
  self.assertEqual(parse('set a timer for 2 ticks',self.root)[1]['seconds'],120)
  self.assertEqual(parse('set a timer for 2 minutes',self.root)[0],'invalid')
  self.assertEqual(parse('set a timer for 2 seconds',self.root)[1]['seconds'],2)
 def test_number_word_deletion_keeps_digits_and_other_words(self):
  self.settings('en',{},numbers={'pair':2},replace_numbers=True)
  self.assertEqual(parse('set timer for pair minutes',self.root)[1]['seconds'],120)
  self.assertEqual(parse('set timer for 2 minutes',self.root)[1]['seconds'],120)
  self.assertEqual(parse('set timer for two minutes',self.root)[0],'invalid')
 def test_generic_custom_stop_only_targets_due_timers_on_this_speaker(self):
  from native_timer_probe import native_command
  self.settings('en',{'timer_stop':['hush now']})
  atomic_json(self.root/'timer_settings.json',{'enabled':True,'native_voice':True})
  store=Store(self.root);pending=store.add(120,backend='native');due=store.add(1,backend='native')
  with patch('native_timer_probe.time.time',return_value=time.time()+3):result=native_command('hush now',self.root)
  self.assertIsNotNone(result);self.assertEqual(result.timer_ids,(due,));self.assertNotIn(pending,result.timer_ids)
