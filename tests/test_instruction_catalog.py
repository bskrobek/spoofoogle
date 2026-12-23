import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import agent_context as context
import assistant_instruction_catalog as catalogs
from assistant_presentation import instruction as presentation
from speech_languages import instruction as speech_instruction

class InstructionCatalogTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'app';self.root.mkdir()
  (self.root/'voice_agent').mkdir()
  (self.root/'voice_agent/AGENTS.md').write_text(context.factory_template('en'),encoding='utf-8')
 def speech(self,code):
  (self.root/'speech_preferences.json').write_text(json.dumps({'speech_language':code}),encoding='utf-8')
 def save(self,value):
  (self.root/'agent_context.json').write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
 def test_language_templates_and_api_policy_are_selected_from_files(self):
  self.speech('pl');self.assertIn('Odpowiadaj po polsku',speech_instruction(self.root));self.assertIn('Celsjusza',presentation(self.root,'pl'))
  self.speech('en');self.assertIn('Respond in English',speech_instruction(self.root));self.assertIn('degrees Celsius',presentation(self.root,'en'))
  self.speech('de');self.assertIn('Antworte auf Deutsch',speech_instruction(self.root))
  self.assertEqual(catalogs.catalog('de')['language'],'de')
  self.speech('tr');self.assertIn('Türkçe',speech_instruction(self.root));self.assertIn('derece Santigrat',presentation(self.root,'tr'))
 def test_invalid_catalog_structure_and_executable_format_fields_are_rejected(self):
  original=catalogs.catalog('en')
  for bad in ({**original,'schema':2},{**original,'speech':'{language_name.__class__}'},{**original,'speech':'{language_code!r}'},{**original,'api_policy':'{unknown}'},{**original,'base_file':'../../private.md'}):
   with self.subTest(bad=bad),self.assertRaises(ValueError):catalogs.validate(bad,'en')
 def test_custom_base_is_separate_from_facts_and_automatic_preferences(self):
  self.speech('pl');self.save({'shared':'House facts','instruction_overrides':{'pl':'My own base instructions.','en':'Other language instructions.'}})
  (self.root/'agent_preferences.json').write_text('{"assistant_name":"Astra","temperature_unit":"fahrenheit"}')
  result=context.effective(self.root)
  self.assertTrue(result['system_instructions'].startswith('My own base instructions.'))
  self.assertIn('Odpowiadaj po polsku',result['system_instructions']);self.assertIn('Astra',result['system_instructions']);self.assertIn('Fahrenheita',result['system_instructions'])
  self.assertEqual(result['configured_context'],{'shared':'House facts','speaker':''})
  self.assertNotIn('Other language instructions.',result['system_instructions'])
 def test_language_switch_preserves_independent_saved_overrides(self):
  self.save({'instruction_overrides':{'pl':'Polska własna instrukcja.','en':'Custom English instruction.'}})
  path=self.root/'agent_context.json';before=path.read_bytes()
  for code,expected in [('pl','Polska własna instrukcja.'),('en','Custom English instruction.'),('pl','Polska własna instrukcja.')]:
   self.speech(code);self.assertEqual(context.instructions(self.root),expected);self.assertEqual(context.instruction_editor(self.root)['source'],'custom')
  self.assertEqual(path.read_bytes(),before)
 def test_restore_uses_current_factory_without_copying_factory_text(self):
  self.speech('pl');self.save({'shared':'Preserved facts','instruction_overrides':{'pl':None,'en':'English stays custom'}})
  self.assertEqual(context.instruction_editor(self.root)['source'],'factory');self.assertEqual(context.instruction_editor(self.root)['text'],context.factory_template('pl'))
  self.assertIn('Jesteś Spoofoogle',context.instructions(self.root));self.assertEqual(context.load(self.root)['instruction_overrides']['en'],'English stays custom')
 def test_factory_updates_do_not_reclassify_old_factory_as_user_facts(self):
  directory=Path(self.temp.name)/'catalogs';directory.mkdir()
  for path in catalogs.FOLDER.glob('*'):
   if path.name.startswith(('AGENTS.','instructions.')) and path.is_file():(directory/path.name).write_bytes(path.read_bytes())
  old=context.factory_template('en');self.save({'shared':'Actual household facts'})
  (directory/'AGENTS.en.md').write_text(old+'\nUpdated factory guidance.',encoding='utf-8')
  with patch.object(catalogs,'FOLDER',directory):
   self.assertTrue(context.factory_text(old));self.assertEqual(context.load(self.root)['shared'],'Actual household facts')
   self.speech('en');self.assertIn('Updated factory guidance.',context.instructions(self.root))
 def test_user_override_survives_factory_updates_and_factory_file_is_never_written(self):
  self.speech('pl');self.save({'instruction_overrides':{'pl':'Private custom base.'}})
  path=self.root/'voice_agent/AGENTS.md';before=path.read_bytes()
  self.assertEqual(context.instructions(self.root),'Private custom base.');context.save_shared(self.root,'Additional facts')
  self.assertEqual(path.read_bytes(),before)
 def test_legacy_custom_file_is_preserved_and_can_be_explicitly_reset(self):
  path=self.root/'voice_agent/AGENTS.md';path.write_text('Legacy private instruction.')
  self.speech('pl');self.assertEqual(context.instructions(self.root),'Legacy private instruction.');self.assertEqual(context.instruction_editor(self.root)['source'],'installation')
  self.save({'instruction_overrides':{'pl':None}})
  self.assertIn('Jesteś Spoofoogle',context.instructions(self.root));self.assertEqual(path.read_text(),'Legacy private instruction.')
 def test_invalid_user_overrides_are_rejected_before_use(self):
  for value in ([],{'PL':'x'},{'../x':'x'},{'pl':3},{'pl':'x'*16001},{'pl':'x\0y'}):
   with self.subTest(value=value),self.assertRaises(ValueError):context.validate({'instruction_overrides':value})
 def test_api_preview_is_exactly_the_instruction_sent_to_the_provider(self):
  import openai_api_backend
  self.speech('en');self.save({'instruction_overrides':{'en':'Custom English base.','pl':'Inactive private base.'}})
  (self.root/'assistant_backend.json').write_text('{"backend":"openai"}')
  with patch.object(openai_api_backend,'optional_mcp_connection',return_value=None):
   instructions,messages,_=openai_api_backend.prompt(self.root,'Hello',[])
  self.assertEqual(instructions,context.effective(self.root)['system_instructions']);self.assertIn(catalogs.catalog('en')['api_policy'],instructions)
  self.assertNotIn('Inactive private base.',instructions);self.assertNotIn('instruction_overrides',json.loads(messages[-1]['content'])['configured_context'])
