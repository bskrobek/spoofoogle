import json,tempfile,unittest
from pathlib import Path
from local_temperature import lookup,answer
class LocalTemperatureTests(unittest.TestCase):
 def test_exact_query_only(self):
  with tempfile.TemporaryDirectory() as d:
   (Path(d)/'local_temperature_queries.json').write_text(json.dumps({'queries':{'jaka jest temperatura w kuchni':{'entity_id':'sensor.kitchen'}}}))
   self.assertEqual(lookup('Jaka jest temperatura w kuchni?',d)['entity_id'],'sensor.kitchen')
   for text in ('Wyłącz światła w kuchni','Jaka jest temperatura w gabinecie','Jaka jest temperatura w kuchni i wyłącz światło'):
    self.assertIsNone(lookup(text,d))
 def test_fresh_state_required_and_formatted(self):
  entry={'entity_id':'sensor.kitchen'}
  state={'entity_id':'sensor.kitchen','state':'21.19','attributes':{'device_class':'temperature','unit_of_measurement':'°C'}}
  self.assertIn('21,2',answer(entry,state))
  self.assertIn('niedostępny',answer(entry,{**state,'state':'unavailable'}))
  with self.assertRaises(ValueError):answer(entry,{**state,'entity_id':'sensor.other'})
  with self.assertRaises(ValueError):answer(entry,{**state,'attributes':{'device_class':'power'}})

 def test_no_room_is_invented_for_another_sensor_and_english_uses_english_format(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);(root/'speech_preferences.json').write_text('{"speech_language":"en"}')
   (root/'agent_preferences.json').write_text('{"temperature_unit":"fahrenheit"}')
   entry={'entity_id':'sensor.example_office'};state={'entity_id':entry['entity_id'],'state':'21.19','attributes':{'device_class':'temperature','unit_of_measurement':'°C'}}
   before=json.dumps(state,sort_keys=True)
   text=answer(entry,state,root=root)
   self.assertEqual(text,'The temperature is 70.1 degrees Fahrenheit.')
   self.assertNotIn('kuchni',text);self.assertNotIn('kitchen',text)
   self.assertEqual(json.dumps(state,sort_keys=True),before)
   self.assertEqual(answer(entry,{**state,'state':'unavailable'},root=root),'The temperature sensor is currently unavailable.')
 def test_localized_answers_and_sensor_identity_are_preserved(self):
  for code,expected in [('pl','Temperatura wynosi'),('de','Die Temperatur beträgt'),('fr','La température est')]:
   with self.subTest(code=code),tempfile.TemporaryDirectory() as directory:
    root=Path(directory);(root/'speech_preferences.json').write_text(json.dumps({'speech_language':code}))
    entry={'entity_id':'sensor.room'};state={'entity_id':'sensor.room','state':'-5','attributes':{'device_class':'temperature','unit_of_measurement':'°C'}}
    self.assertTrue(answer(entry,state,root=root).startswith(expected))
    self.assertNotIn('kuchni',answer(entry,state,root=root))
    with self.assertRaises(ValueError):answer(entry,{**state,'entity_id':'sensor.other'},root=root)
