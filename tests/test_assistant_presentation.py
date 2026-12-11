import datetime,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from agent_preferences import validate,load
from assistant_presentation import clock_context,format_temperatures,temperature
from agent_context import effective,load as context_load,save_shared,factory_template,shared_source

class AssistantPresentationTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'app';self.root.mkdir()
  (self.root/'voice_agent').mkdir();(self.root/'voice_agent/AGENTS.md').write_text(factory_template('en'),encoding='utf-8')
 def settings(self,**values):
  (self.root/'agent_preferences.json').write_text(json.dumps(values),encoding='utf-8')
 def speech(self,code):
  (self.root/'speech_preferences.json').write_text(json.dumps({'speech_language':code}),encoding='utf-8')
 def test_existing_settings_receive_compatible_presentation_defaults(self):
  self.settings(reasoning_effort='high',reply_style='normal')
  result=load(self.root)
  self.assertEqual(result['assistant_name'],'Spoofoogle');self.assertEqual(result['timezone'],'server')
  self.assertEqual(result['temperature_unit'],'celsius');self.assertEqual(result['time_format'],'24h');self.assertEqual(result['reasoning_effort'],'high')
 def test_invalid_identity_units_format_and_timezone_are_rejected(self):
  for value in ({'assistant_name':''},{'assistant_name':'x\ny'},{'assistant_name':'x'*61},{'grammatical_gender':'other'},{'temperature_unit':'kelvin'},{'time_format':'13h'},{'timezone':'../../etc/passwd'},{'timezone':'Europe/Invalid'}):
   with self.subTest(value=value),self.assertRaises(ValueError):validate(value)
 def test_factory_instructions_follow_response_language_preserve_facts_and_name(self):
  self.settings(assistant_name='Astra',grammatical_gender='feminine',temperature_unit='fahrenheit',time_format='12h',timezone='Europe/Warsaw')
  (self.root/'agent_context.json').write_text(json.dumps({'shared':'User facts stay in their original language','speaker':'Private room note'}))
  before=(self.root/'voice_agent/AGENTS.md').read_bytes();self.speech('pl')
  context=effective(self.root)
  self.assertIn('Jesteś Astra',context['system_instructions']);self.assertIn('Odpowiadaj po polsku',context['system_instructions'])
  self.assertIn('rodzaju żeńskim',context['system_instructions']);self.assertIn('Fahrenheita',context['system_instructions'])
  self.assertIn('12h',context['system_instructions']);self.assertIn('Europe/Warsaw',context['system_instructions'])
  self.assertEqual(context['configured_context']['shared'],'User facts stay in their original language')
  self.assertEqual(shared_source(self.root),'agent_context.json');save_shared(self.root,'new household facts')
  self.assertEqual((self.root/'voice_agent/AGENTS.md').read_bytes(),before)
  self.speech('en');self.assertIn('You are Astra',effective(self.root)['system_instructions']);self.assertIn('Respond in English',effective(self.root)['system_instructions'])
 def test_custom_instruction_file_is_preserved_instead_of_translated(self):
  path=self.root/'voice_agent/AGENTS.md';path.write_text('My custom instruction.')
  self.speech('pl');self.assertTrue(effective(self.root)['system_instructions'].startswith('My custom instruction.'))
  self.assertEqual(path.read_text(),'My custom instruction.')
 def test_timezone_and_12_hour_format_handle_summer_and_winter(self):
  self.settings(timezone='Europe/Warsaw',time_format='12h')
  winter=clock_context(self.root,datetime.datetime(2026,1,1,17,30,tzinfo=datetime.timezone.utc))
  summer=clock_context(self.root,datetime.datetime(2026,7,1,17,30,tzinfo=datetime.timezone.utc))
  self.assertEqual(winter['display'],'06:30 PM');self.assertTrue(winter['iso8601'].endswith('+01:00'))
  self.assertEqual(summer['display'],'07:30 PM');self.assertTrue(summer['iso8601'].endswith('+02:00'))
  self.settings(timezone='Europe/Warsaw',time_format='24h')
  self.assertEqual(clock_context(self.root,datetime.datetime(2026,1,1,17,30,tzinfo=datetime.timezone.utc))['display'],'18:30')
 def test_server_timezone_uses_aware_server_time(self):
  self.settings(timezone='server')
  result=clock_context(self.root,datetime.datetime(2026,1,1,tzinfo=datetime.timezone.utc))
  self.assertEqual(result['timezone'],'server');self.assertTrue(datetime.datetime.fromisoformat(result['iso8601']).utcoffset() is not None)
 def test_temperature_formats_known_units_without_guessing_other_numbers(self):
  self.settings(temperature_unit='fahrenheit');self.speech('pl')
  self.assertEqual(format_temperatures('Temperatura wynosi 20 °C. Timer 10 minut.',self.root),'Temperatura wynosi 68 stopni Fahrenheita. Timer 10 minut.')
  self.assertEqual(format_temperatures('Wartość 20 K i liczba 12.',self.root),'Wartość 20 K i liczba 12.')
  self.settings(temperature_unit='celsius');self.speech('en')
  self.assertEqual(format_temperatures('Temperature: 68 degrees Fahrenheit.',self.root),'Temperature: 20 degrees Celsius.')
  self.assertAlmostEqual(temperature(-40,'°C','°F'),-40)
 def test_local_sensor_conversion_uses_source_unit_without_mutating_state(self):
  from local_temperature import answer
  self.settings(temperature_unit='fahrenheit')
  state={'entity_id':'sensor.example','state':'20','attributes':{'device_class':'temperature','unit_of_measurement':'°C'}}
  before=json.dumps(state,sort_keys=True)
  self.assertIn('68',answer({'entity_id':'sensor.example'},state,root=self.root))
  self.assertIn('Fahrenheita',answer({'entity_id':'sensor.example'},state,root=self.root))
  self.assertEqual(json.dumps(state,sort_keys=True),before)
 def test_api_context_contains_configured_clock_and_identity(self):
  import openai_api_backend
  self.settings(assistant_name='Astra',timezone='Asia/Tokyo',time_format='12h')
  (self.root/'voice_device.json').write_text('{"standalone":true}')
  with patch.object(openai_api_backend,'optional_mcp_connection',return_value=None):
   instructions,messages,prefs=openai_api_backend.prompt(self.root,'What time is it?',[])
  payload=json.loads(messages[-1]['content'])
  self.assertEqual(payload['local_clock']['timezone'],'Asia/Tokyo')
  self.assertEqual(payload['local_clock']['time_format'],'12h')
  self.assertTrue(payload['local_time'].endswith('+09:00'));self.assertIn('Astra',instructions)
