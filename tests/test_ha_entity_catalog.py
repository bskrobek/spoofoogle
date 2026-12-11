import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import ha_entity_catalog as catalog


class CatalogTests(unittest.TestCase):
    def test_default_timeout_is_12_seconds_and_explicit_short_limits_are_preserved(self):
        from unittest.mock import MagicMock
        response=MagicMock();response.__enter__.return_value=response
        response.headers={};response.read.return_value=b'{"result":{"protocolVersion":"2025-03-26"}}'
        opener=MagicMock();opener.open.return_value=response
        with tempfile.TemporaryDirectory() as directory:
            config=Path(directory)/'config.toml'
            config.write_text('[mcp_servers.home-assistant]\nurl="http://127.0.0.1/mcp"\n')
            with patch.object(catalog.urllib.request,'build_opener',return_value=opener):
                default=catalog.Client(config_path=config)
                self.assertEqual(default.timeout,12)
                self.assertTrue(all(call.kwargs['timeout']==12 for call in opener.open.call_args_list))
                opener.open.reset_mock()
                short=catalog.Client(timeout=3,config_path=config)
                self.assertEqual(short.timeout,3)
                self.assertTrue(all(call.kwargs['timeout']==3 for call in opener.open.call_args_list))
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

    def test_refresh_reads_registries_and_caches_only_identity_and_room(self):
        calls=[]
        snapshots={
            'get_states':[{'entity_id':'switch.test','state':'on','attributes':{'friendly_name':'Test plug','private':'not-cached'}}],
            'config/entity_registry/list':[{'entity_id':'switch.test','device_id':'child'}],
            'config/device_registry/list':[{'id':'child','via_device_id':'parent'},{'id':'parent','area_id':'room_id'}],
            'config/area_registry/list':[{'area_id':'room_id','name':'Displayed room'}]}
        class Client:
            def __init__(self,timeout):self.timeout=timeout
            def rpc(self,method,params):
                calls.append(params)
                command=params['arguments'].get('ws_command')
                return {'structuredContent':{'success':True,'result':snapshots.get(command,[])}}
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'catalog.json'
            with patch.object(catalog,'CACHE',path),patch.object(catalog,'Client',Client):
                result=catalog.refresh()
                report=json.loads(path.read_text())
                self.assertEqual(result['count'],1)
                self.assertEqual(report['entities'],[{'entity_id':'switch.test','friendly_name':'Test plug','area':'Displayed room'}])
                self.assertNotIn('not-cached',path.read_text())
                self.assertNotIn('"state"',path.read_text())
                self.assertEqual([x['arguments']['ws_command'] for x in calls[1:]],list(snapshots))
                self.assertTrue(all(x['name']=='ha_call_service' for x in calls[1:]))
                before=path.read_bytes()
                with patch.object(Client,'rpc',side_effect=TimeoutError):
                    with self.assertRaises(TimeoutError):catalog.refresh()
                self.assertEqual(path.read_bytes(),before)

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
                self.assertIn('gabinet',result[0]['area_aliases'])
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

    def test_english_domain_hints_keep_metadata_read_only(self):
        entries=[{'entity_id':'light.room','area':'Room','state':'on'},{'entity_id':'switch.plug','area':'Room'},{'entity_id':'cover.blinds','area':'Room'},{'entity_id':'sensor.humidity','area':'Room'}]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'catalog.json';path.write_text(json.dumps({'updated':time.time(),'entities':entries}))
            with patch.object(catalog,'CACHE',path):
                for query,entity in [('Turn on the room lights','light.room'),('Smart plug in the room','switch.plug'),('Close the blinds','cover.blinds'),('What is the humidity','sensor.humidity')]:
                    result=catalog.context(query);self.assertEqual(result[0]['entity_id'],entity);self.assertNotIn('state',result[0])
                self.assertEqual(catalog.context('Book my flight'),[])
    def test_english_read_prefetch_never_runs_for_control_or_compound_action(self):
        from unittest.mock import Mock
        client=Mock();client.rpc.return_value={'structuredContent':{'success':True,'has_more':False,'entities':[{'entity_id':'light.room','state':'on'}]}}
        with patch.object(catalog,'Client',return_value=client) as factory:
            for query in ('Which lights are on?','Are the lights off?','Please check the room lamps','Które światła są włączone?'):
                self.assertIsNotNone(catalog.prefetch_states(query))
            for call in client.rpc.call_args_list:
                self.assertEqual(call.args[1]['name'],'ha_search');self.assertEqual(call.args[1]['arguments']['domain_filter'],'light')
            factory.reset_mock();client.reset_mock()
            for query in ('Turn off the lights','Which lights are on and turn them off','Check lights and lock the door','Are the lights on? Set the thermostat','Włącz światło','Sprawdź światła i wyłącz je'):
                self.assertIsNone(catalog.prefetch_states(query))
            factory.assert_not_called();client.rpc.assert_not_called()
    def test_room_name_boundaries_do_not_rank_hall_as_hallway(self):
        entries=[{'entity_id':'light.hall','area':'Hall'},{'entity_id':'light.hallway','area':'Hallway'}]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'catalog.json';path.write_text(json.dumps({'updated':time.time(),'entities':entries}))
            with patch.object(catalog,'CACHE',path):self.assertEqual(catalog.context('Hallway lights')[0]['entity_id'],'light.hallway')
