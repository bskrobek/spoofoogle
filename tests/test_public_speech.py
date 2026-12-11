import hashlib,json,shutil,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import speech_languages as languages,speech_preferences as preferences,speech_models
from mini_timers import parse,command_for
from native_timer_probe import native_command,confirmation

class PublicSpeechTests(unittest.TestCase):
 def test_install_hint_follows_whisper_instead_of_piper_language(self):
  for voice_language,recognition in [('pl','en'),('en','pl'),('pl','de')]:
   with self.subTest(voice_language=voice_language,recognition=recognition):
    data=languages.installation_preferences(voice_language,whisper_language=recognition)
    self.assertEqual(data['whisper_prompt'],languages.PROFILES[recognition]['prompt'])
    self.assertEqual(data['speech_language'],voice_language)

 def test_response_language_reaches_instructions_without_rewriting_device_names(self):
  from agent_context import effective
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir()
   (root/'voice_device.json').write_text(json.dumps({'name':'Bathroom','room':'Łazienka'}))
   for code in languages.PROFILES:
    data=languages.installation_preferences(code);preferences.validate(data)
    (root/'speech_preferences.json').write_text(json.dumps(data))
    context=effective(root)
    self.assertEqual(context['speech_language'],code)
    self.assertIn('Odpowiadaj po polsku' if code=='pl' else 'Respond in '+languages.PROFILES[code]['english_name'],context['system_instructions'])
    self.assertEqual(context['current_voice_device']['room'],'Łazienka')
   self.assertIsNone(languages.transcription_language({'whisper_language':'auto'}))
   with self.assertRaises(ValueError):preferences.validate({'speech_language':'de','piper_voice':'pl_PL-gosia-medium'})
 def test_explicit_multilingual_timer_duration_and_native_confirmation(self):
  cases=[('en','set a timer for two minutes'),('de','stelle einen Timer auf zwei Minuten'),('fr','mets un minuteur pour deux minutes'),('es','pon un temporizador para dos minutos'),('it','imposta un timer per due minuti'),('nl','zet een timer voor twee minuten')]
  for code,question in cases:
   with self.subTest(code=code),tempfile.TemporaryDirectory() as d:
    self.assertEqual(parse(question),('create',{'seconds':120,'name':''}))
    root=Path(d)/'app';root.mkdir()
    settings=languages.installation_preferences(code)
    custom={'de':'stelle einen Timer auf {duration}','fr':'mets un minuteur pour {duration}','es':'pon un temporizador para {duration}','it':'imposta un timer per {duration}','nl':'zet een timer voor {duration}'}
    if code in custom:
     unit={'de':'minuten','fr':'minutes','es':'minutos','it':'minuti','nl':'minuten'}[code];word={'de':'zwei','fr':'deux','es':'dos','it':'due','nl':'twee'}[code]
     settings['voice_command_profiles']={code:{'phrases':{'timer_create':[custom[code]]},'units':{'minutes':[unit]},'numbers':{word:2}}}
    (root/'speech_preferences.json').write_text(json.dumps(settings))
    (root/'timer_settings.json').write_text(json.dumps({'enabled':True,'native_voice':True}))
    result=native_command(question,root)
    self.assertIsNotNone(result)
    self.assertEqual(confirmation(result,root),languages.timer_message(root,'created',duration=languages.duration_text(120,code)))
 def test_negated_descriptive_and_alarm_requests_do_not_create_or_cancel(self):
  for text in ['do not set a timer for two minutes','explain how to set a timer for two minutes','stelle keinen timer','zet een wekker voor twee minuten','stop timer and turn off lights','set a timer for many minutes','set a timer for 90000 seconds']:
   with self.subTest(text=text):
    command=parse(text)
    self.assertFalse(command and command[0] in ('create','cancel','cancel_all'))
 def test_english_clarification_requires_number_and_explicit_unit(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir()
   (root/'speech_preferences.json').write_text(json.dumps({'whisper_language':'en'}))
   self.assertEqual(command_for('set a timer',root)[0],'invalid')
   self.assertIsNone(command_for('tomorrow',root))
   command_for('set a timer',root)
   self.assertEqual(command_for('two minutes',root),('create',{'seconds':120,'name':''}))
 def test_piper_integrity_failure_never_publishes_weights(self):
  self._piper_download(corrupt=True)
 def test_piper_download_publishes_verified_weights_and_model_card(self):
  self._piper_download(corrupt=False)
 def _piper_download(self,corrupt):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir();remote=Path(d)/'remote';remote.mkdir()
   contents={'en/en_US/lessac/medium/en_US-lessac-medium.onnx':b'valid-model','en/en_US/lessac/medium/en_US-lessac-medium.onnx.json':b'{}'}
   info={'id':'en_US-lessac-medium','repository':'rhasspy/piper-voices','revision':'a'*40,'model_card_path':'en/en_US/lessac/medium/MODEL_CARD','files':{name:{'size_bytes':len(raw),'md5_digest':hashlib.md5(raw).hexdigest()} for name,raw in contents.items()}}
   (root/'piper_catalog.json').write_text(json.dumps({'voices':[info]}))
   def fetch(repo_id,filename,**kwargs):
    path=remote/Path(filename).name
    path.write_bytes(b'bad' if corrupt and filename.endswith('.onnx') else contents.get(filename,b'Model license: example'))
    return str(path)
   with patch('huggingface_hub.hf_hub_download',side_effect=fetch),patch('voice_catalog.verify_model') as verify:
    if corrupt:
     with self.assertRaises(RuntimeError):speech_models.download_piper(root,info['id'])
     verify.assert_not_called()
     self.assertFalse((Path(d)/'models/piper/en_US-lessac-medium.onnx').exists())
    else:
     result=speech_models.download_piper(root,info['id']);self.assertTrue(result['downloaded']);verify.assert_called_once()
     self.assertEqual((Path(d)/'models/piper/en_US-lessac-medium.onnx').read_bytes(),b'valid-model')
     self.assertTrue(list((Path(d)/'models/piper').glob('*MODEL_CARD*')))

class DashboardMcpTests(unittest.TestCase):
 def test_catalog_uses_dashboard_mcp_without_personal_codex_configuration(self):
  from ha_entity_catalog import Client
  connection={'url':'http://127.0.0.1:8124/mcp','headers':{'Authorization':'Bearer synthetic-only'},'source':'panel'}
  with patch('ai_backend_settings.mcp_connection',return_value=connection),patch.object(Client,'rpc',return_value={}) as rpc:
   client=Client()
   self.assertEqual(client.url,connection['url'])
   self.assertEqual(client.headers['Authorization'],'Bearer synthetic-only')
   self.assertEqual(rpc.call_count,2)

class PublicFixtureTests(unittest.TestCase):
 def test_exported_template_has_no_query_logging_or_opaque_session_payload(self):
  from audit_wire import fields
  from cast_offline_reference_sender import load_reference,MANIFEST
  messages=load_reference();manifest=json.loads(MANIFEST.read_text())
  self.assertTrue(manifest['query_and_logging_payloads_removed'])
  self.assertTrue(manifest['opaque_session_context_removed'])
  types={b'assistant.api.params.RequestLoggingParams',b'assistant.api.params.ResponseLoggingParams',b'assistant.api.params.QueryContextParams'}
  checked=[]
  def visit(raw,depth=0):
   if depth>24:return
   try:items=fields(raw)
   except ValueError:return
   if any(n==1 and w==2 and value in types for n,w,value in items):
    payload=[value for n,w,value in items if n==2 and w==2]
    self.assertTrue(all(not value for value in payload));checked.append(True)
   for n,w,value in items:
    if w==2:visit(value,depth+1)
  for message in messages:visit(message[5:])
  self.assertEqual(len(checked),3)
  envelope=dict((n,value) for n,w,value in fields(messages[4][5:]) if w==2)[116159443]
  self.assertTrue(all(not value for n,w,value in fields(envelope) if n in (2,19) and w==2))

class InstallerPlanTests(unittest.TestCase):
 def test_dry_run_reports_selected_languages_without_writing_configuration(self):
  import subprocess,sys
  project=Path(__file__).resolve().parents[1]
  before={p.name for p in (project/'app').glob('*.json')}
  result=subprocess.run([sys.executable,str(project/'linux/configure_install.py'),'--dry-run','--speech-language','de','--whisper-language','auto','--whisper-model','tiny'],capture_output=True,text=True,check=True)
  plan=json.loads(result.stdout)
  self.assertFalse(plan['writes']);self.assertEqual(plan['preferences']['speech_language'],'de')
  self.assertEqual(plan['preferences']['whisper_language'],'auto')
  self.assertEqual(plan['preferences']['piper_voice'],'de_DE-thorsten-medium')
  self.assertEqual(before,{p.name for p in (project/'app').glob('*.json')})
 def test_installer_shell_syntax(self):
  import subprocess
  project=Path(__file__).resolve().parents[1]
  subprocess.run(['bash','-n',str(project/'install.sh')],check=True,capture_output=True)

class PublicSilenceTests(unittest.TestCase):
 def test_exported_audio_fixture_contains_silence_instead_of_recorded_speech(self):
  import av,io,numpy as np
  from audit_wire import fields
  from cast_offline_reference_sender import load_reference
  parts=[]
  for index,message in enumerate(load_reference()):
   if index not in (5,6,7,8,13,14):continue
   for n,w,value in fields(message[5:]):
    if n==28599812 and w==2:parts.extend(raw for k,t,raw in fields(value) if k==1 and t==2)
  with av.open(io.BytesIO(b''.join(parts))) as audio:
   decoded=[frame.to_ndarray() for frame in audio.decode(audio=0)]
  self.assertTrue(decoded)
  peak=max(float(np.max(np.abs(frame))) for frame in decoded)
  self.assertLessEqual(peak,0.0001)
