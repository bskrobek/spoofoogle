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
