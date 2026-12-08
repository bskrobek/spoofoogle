import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from panel_data import atomic_json,read_json
from device_onboarding import key_for,profile_path
from speaker_ha_binding import bind,HABindingError

class FakeHA:
 def __init__(self):
  self.devices=[{'id':'b'*32,'area_id':'area_7af2','identifiers':[['cast','11111111-2222-4333-8444-555555555555']],'entities':[{'platform':'cast','entity_id':'media_player.demo'}]}]
  self.areas=[{'area_id':'area_7af2','name':'Reading Nook'}]
  self.has_more=False
 def rpc(self,method,request):
  name=request['name']
  if name=='ha_get_device':data={'devices':self.devices,'has_more':self.has_more}
  elif name=='ha_list_floors_areas':data={'unassigned_areas':self.areas}
  elif name=='ha_get_skill_guide':data={}
  else:raise AssertionError('Unexpected HA call: '+name)
  return {'structuredContent':data}

class HABindingTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)/'app';self.root.mkdir()
  self.profile={'id':'11111111222243338444555555555555','mac':'02:00:00:00:00:10','state':'checked'}
  self.ha=FakeHA()
  self.music=patch('speaker_music_binding.discover',return_value=None);self.music.start();self.addCleanup(self.music.stop)
 def test_binding_stores_display_name_and_keeps_stable_area_and_device_ids(self):
  saved=profile_path(self.root,key_for(self.profile['id']));atomic_json(saved,self.profile)
  result=bind(self.profile,self.root,self.ha)
  self.assertEqual(result['room'],'Reading Nook')
  self.assertEqual(result['ha_area_id'],'area_7af2')
  self.assertEqual(result['ha_device_id'],'b'*32)
  self.assertEqual(read_json(saved,{})['room'],'Reading Nook')
  self.assertTrue(read_json(saved,{})['agent_available'])
  self.assertEqual(read_json(saved,{})['state'],'checked')
 def test_missing_cast_reports_required_integration_without_writing_binding(self):
  self.ha.devices=[]
  with self.assertRaises(HABindingError) as caught:bind(self.profile,self.root,self.ha)
  self.assertEqual(caught.exception.code,'ha_cast_missing')
  self.assertFalse((self.root/'device_agent_bindings.json').exists())
 def test_missing_area_name_never_falls_back_to_technical_id(self):
  self.ha.areas=[]
  with self.assertRaises(HABindingError) as caught:bind(self.profile,self.root,self.ha)
  self.assertEqual(caught.exception.code,'ha_area_name_missing')
  self.assertFalse((self.root/'device_agent_bindings.json').exists())
 def test_unassigned_cast_device_requests_room_assignment(self):
  self.ha.devices[0]['area_id']=None
  with self.assertRaises(HABindingError) as caught:bind(self.profile,self.root,self.ha)
  self.assertEqual(caught.exception.code,'ha_area_missing')
 def test_truncated_ha_catalog_is_not_reported_as_missing_cast(self):
  self.ha.has_more=True
  with self.assertRaises(HABindingError) as caught:bind(self.profile,self.root,self.ha)
  self.assertEqual(caught.exception.code,'ha_cast_catalog_incomplete')
