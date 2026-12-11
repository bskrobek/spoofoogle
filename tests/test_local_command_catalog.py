import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import local_command_catalog as catalogs
from local_voice_commands import profile,for_root
from mini_timers import parse
from speech_preferences import load

class LocalCommandCatalogTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.base=Path(self.temp.name);self.directory=self.base/'catalogs';self.directory.mkdir();self.root=self.base/'app';self.root.mkdir()
  for code in ('pl','en'):(self.directory/(code+'.json')).write_bytes((catalogs.PACK_DIRECTORY/(code+'.json')).read_bytes())
  self.patcher=patch.object(catalogs,'PACK_DIRECTORY',self.directory);self.patcher.start();self.addCleanup(self.patcher.stop)
 def write(self,code,value):
  (self.directory/(code+'.json')).write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
 def german(self):
  value=catalogs.load_pack('en');value['language']='de'
  value['phrases'].update(timer_create=['stelle timer auf {duration}','stelle timer auf {duration} namens {name}'],timer_cancel=['stoppe timer','stoppe timer {name}'],timer_silence=['ruhe timer'])
  value['units']={'seconds':['sekunden'],'minutes':['minuten'],'hours':['stunden']};value['numbers']={'zwei':2,'fünf':5}
  return value
 def save(self,value):
  path=self.root/'speech_preferences.json';path.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8');return path
 def test_missing_pack_falls_back_and_new_pack_is_used_without_settings_rewrite(self):
  path=self.save({'whisper_language':'de','voice_command_profiles':{'de':{'replace_actions':['timer_silence'],'phrases':{'timer_silence':['eigene ruhe']},'replace_units':['minutes'],'units':{'minutes':['takte']},'numbers':{'paar':2}}}})
  before=path.read_bytes();self.assertEqual(for_root(self.root)['base_language'],'en')
  self.write('de',self.german());current=for_root(self.root)
  self.assertEqual(current['language'],'de');self.assertEqual(current['base_language'],'de')
  self.assertEqual(current['units']['seconds'],['sekunden']);self.assertEqual(current['units']['minutes'],['takte'])
  self.assertEqual(parse('eigene ruhe',self.root),('silence',{}));self.assertIsNone(parse('ruhe timer',self.root))
  self.assertEqual(parse('stelle timer auf paar takte',self.root),('create',{'seconds':120,'name':''}))
  self.assertEqual(path.read_bytes(),before)
 def test_factory_templates_and_accented_number_words_are_executable(self):
  self.write('de',self.german());self.save({'whisper_language':'de'})
  self.assertEqual(parse('stelle timer auf fünf minuten namens tee',self.root),('create',{'seconds':300,'name':'tee'}))
  self.assertEqual(parse('stoppe timer tee',self.root),('cancel',{'name':'tee'}))
  self.assertIsNone(parse('set a timer for 2 minutes',self.root))
 def test_auto_stays_english_and_locale_variants_resolve_safely(self):
  self.write('de',self.german())
  self.assertEqual(profile({'whisper_language':'de-DE'})['base_language'],'de')
  self.assertEqual(profile({'whisper_language':'de_DE'})['base_language'],'de')
  self.assertEqual(profile({'whisper_language':'auto'})['base_language'],'en')
  self.assertEqual(profile({'whisper_language':'../../de'})['base_language'],'en')
 def test_malformed_incomplete_duplicate_and_oversized_packs_fall_back(self):
  for raw in ('{','{"schema":1,"schema":1}',json.dumps({'schema':1,'language':'de'}),' '*65537):
   (self.directory/'de.json').write_text(raw)
   self.assertEqual(profile({'whisper_language':'de'})['base_language'],'en')
 def test_invalid_templates_and_ambiguous_time_units_are_rejected(self):
  for mutate in (lambda p:p['phrases'].update(timer_create=['{duration}']),lambda p:p['phrases'].update(ha_sync=['sync {name}']),lambda p:p['units'].update(hours=['minuten']),lambda p:p['numbers'].update(zwei=True)):
   value=self.german();mutate(value);self.write('de',value)
   self.assertEqual(profile({'whisper_language':'de'})['base_language'],'en')
 def test_legacy_replacements_empty_actions_and_other_profiles_are_preserved(self):
  self.write('de',self.german())
  settings={'whisper_language':'de','voice_command_profiles':{'de':{'use_defaults':False,'phrases':{'timer_silence':['eigene ruhe'],'timer_list':[]}},'en':{'phrases':{'timer_list':['my own countdowns']}}}}
  path=self.save(settings);before=path.read_bytes()
  self.assertEqual(parse('eigene ruhe',self.root),('silence',{}));self.assertIsNone(parse('ruhe timer',self.root));self.assertEqual(for_root(self.root)['phrases']['timer_list'],[])
  self.assertEqual(load(self.root)['voice_command_profiles']['en']['phrases']['timer_list'],['my own countdowns'])
  self.assertEqual(path.read_bytes(),before)
 def test_existing_custom_command_has_priority_over_new_catalog_collision(self):
  self.save({'whisper_language':'de','voice_command_profiles':{'de':{'phrases':{'ha_sync':['ruhe timer']}}}})
  self.write('de',self.german());current=for_root(self.root)
  self.assertIn('ruhe timer',current['phrases']['ha_sync']);self.assertNotIn('ruhe timer',current['phrases']['timer_silence'])
  self.assertIsNone(parse('ruhe timer',self.root))
 def test_sources_distinguish_factory_and_custom_fields(self):
  current=profile({'whisper_language':'de','voice_command_profiles':{'de':{'phrases':{'timer_list':['meine timer']},'units':{'minutes':['takte']},'numbers':{'paar':2}}}})
  self.assertEqual(current['sources']['phrases']['timer_create'],'catalog');self.assertEqual(current['sources']['phrases']['timer_list'],'custom')
  self.assertEqual(current['sources']['units']['minutes'],'custom');self.assertEqual(current['sources']['numbers'],'custom')
 def test_catalog_cache_picks_up_a_changed_file(self):
  value=self.german();self.write('de',value);self.assertEqual(profile({'whisper_language':'de'})['defaults']['timer_silence'],['ruhe timer'])
  value['phrases']['timer_silence']=['ruhe bitte timer'];self.write('de',value)
  self.assertEqual(profile({'whisper_language':'de'})['defaults']['timer_silence'],['ruhe bitte timer'])

 def test_personal_command_keeps_priority_over_legacy_timer_grammar(self):
  self.save({'whisper_language':'pl','voice_command_profiles':{'pl':{'phrases':{'ha_sync':['uruchom minutnik 2 minuty']}}}})
  value=catalogs.load_pack('pl');value['phrases']['timer_create'].append('uruchom minutnik {duration}');self.write('pl',value)
  self.assertIsNone(parse('uruchom minutnik 2 minuty',self.root))
  self.assertIn('uruchom minutnik 2 minuty',for_root(self.root)['phrases']['ha_sync'])
