import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import ha_entity_catalog as catalog


class CatalogTests(unittest.TestCase):
    def test_fresh_prefetch_is_mcp_read_and_is_not_used_for_control(self):
        class Client:
            def __init__(self,timeout): pass
            def rpc(self,method,params):
                self.assertion=None
                return {'structuredContent':{'success':True,'has_more':False,'entities':[
                    {'entity_id':'light.kitchen','state':'on','friendly_name':'Kitchen','secret':'not-needed'}]}}
        with patch.object(catalog,'Client',Client):
            read=catalog.prefetch_states('Sprawdź jakie światła są włączone')
            self.assertEqual(read['entities'][0]['state'],'on')
            self.assertNotIn('secret',read['entities'][0])
            self.assertIsNone(catalog.prefetch_states('Włącz światło w kuchni'))

    def test_metadata_context_never_supplies_live_states_and_expires(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'catalog.json'
            data={'updated':time.time(),'entities':[{'entity_id':'light.kitchen','friendly_name':'Kitchen'},
                                                   {'entity_id':'sensor.temperature','friendly_name':'Temperature'}]}
            path.write_text(json.dumps(data))
            with patch.object(catalog,'CACHE',path):
                self.assertEqual(catalog.context('Jakie światła są włączone?'),[data['entities'][0]])
                data['updated']-=3601
                path.write_text(json.dumps(data))
                self.assertEqual(catalog.context('światło'),[])

    def test_refresh_paginates_and_drops_state_values(self):
        calls=[]
        class Client:
            def rpc(self,method,params):
                calls.append(params['arguments']['offset'])
                return {'structuredContent':{'success':True,'has_more':len(calls)==1,
                    'entities':[{'entity_id':'light.'+str(len(calls)),'friendly_name':'Lamp',
                                 'state':'on','attributes':{'private':'not-cached'}}]}}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with patch.object(catalog,'ROOT',root),patch.object(catalog,'CACHE',root/'catalog.json'),patch.object(catalog,'Client',Client):
                catalog.refresh()
                report=(root/'catalog.json').read_text()
            self.assertEqual(calls,[0,100])
            self.assertNotIn('not-cached',report)
            self.assertNotIn('"state"',report)

    def test_polish_room_prioritizes_metadata_without_dropping_other_rooms(self):
        items=[{'entity_id':'light.kitchen','friendly_name':'Kitchen','area':'Kitchen'},
               {'entity_id':'light.example_office','friendly_name':'Office Lights','area':'Office','state':'on'},
               {'entity_id':'light.example_office_one','friendly_name':'Office One','area':'Office'}]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'catalog.json'
            path.write_text(json.dumps({'updated':time.time(),'entities':items}))
            with patch.object(catalog,'CACHE',path):
                result=catalog.context('Wylacz swiatla w gabinecie')
                self.assertEqual(result[0]['entity_id'],'light.example_office')
                self.assertEqual(len(result),3)
                self.assertNotIn('state',result[0])
                self.assertIn('gabinet',result[0]['polish_area_word_stems'])
                multi=catalog.context('Swiatla w kuchni i gabinecie')
                self.assertEqual({e['entity_id'] for e in multi},{e['entity_id'] for e in items})

    def test_room_ranking_happens_before_context_limit(self):
        items=[{'entity_id':f'sensor.kitchen_{i}','area':'Kitchen'} for i in range(100)]
        items.append({'entity_id':'sensor.office_temperature','area':'Office'})
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'catalog.json'
            path.write_text(json.dumps({'updated':time.time(),'entities':items}))
            with patch.object(catalog,'CACHE',path):
                result=catalog.context('Temperatura w biurze')
                self.assertEqual(len(result),80)
                self.assertEqual(result[0]['entity_id'],'sensor.office_temperature')
