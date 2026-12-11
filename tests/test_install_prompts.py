import importlib.util,io,json,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

class InstallerPromptTests(unittest.TestCase):
 def setUp(self):
  source=Path(__file__).resolve().parents[1]
  spec=importlib.util.spec_from_file_location('configure_prompt_test',source/'linux/configure_install.py')
  self.module=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.module)
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.project=Path(self.temp.name);(self.project/'app').mkdir()
  shutil.copyfile(source/'app/piper_catalog.json',self.project/'app/piper_catalog.json')
  self.module.PROJECT=self.project
 def run_choices(self,argv,answers):
  with patch('builtins.input',side_effect=answers) as prompts,patch.object(self.module.getpass,'getpass',return_value='synthetic-panel-password') as password,patch('sys.stdout',new=io.StringIO()):
   self.module.choices(argv)
  self.assertEqual(password.call_count,2)
  return prompts,json.loads((self.project/'app/speech_preferences.json').read_text())
 def test_explicit_speech_options_skip_redundant_prompts_but_still_request_password(self):
  prompts,value=self.run_choices(['--speech-language','pl','--whisper-language','pl','--whisper-model','base'],[])
  prompts.assert_not_called();self.assertEqual(value['speech_language'],'pl');self.assertEqual(value['whisper_language'],'pl');self.assertEqual(value['whisper_model'],'base')
 def test_only_missing_options_are_prompted_and_equals_syntax_is_respected(self):
  prompts,value=self.run_choices(['--speech-language=pl'],['small','pl'])
  self.assertEqual(prompts.call_count,2);self.assertEqual(value['speech_language'],'pl');self.assertEqual(value['whisper_model'],'small')
 def test_without_speech_options_all_three_questions_remain_available(self):
  prompts,value=self.run_choices([],['pl','base','pl'])
  self.assertEqual(prompts.call_count,3);self.assertEqual(value['speech_language'],'pl')
