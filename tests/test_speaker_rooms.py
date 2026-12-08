import copy,json,unittest
from unittest.mock import patch
import test_multi_speaker
import test_panel
from panel_data import read_json,atomic_json
from device_onboarding import profile_path
from speaker_settings import settings,save as save_settings
from speaker_rooms import read,save
from panel_areas import save_name

class HA:
 def __init__(self):
  self.devices={}
  for ident,did,area in [('office','b'*32,'gabinet'),('second-gen1','c'*32,'sypialnia'),('bathroom','d'*32,'lazienka')]:
   self.devices[did]={'id':did,'area_id':area,'identifiers':[['cast',ident]],'entities':[{'platform':'cast','entity_id':'media_player.synthetic_'+ident if ident!='bathroom' else 'media_player.synthetic_bathroom'}]}
  self.devices['a'*32]={'id':'a'*32,'area_id':'lazienka','entities':[]}
  self.catalog=[{'area_id':k,'name':v,'aliases':[]} for k,v in [('gabinet','Office'),('sypialnia','Bedroom'),('lazienka','Bathroom')]]
  self.writes=[];self.ignore_write=False
 def rpc(self,method,request):
  name=request['name'];a=request['arguments'];out={'success':True}
  if name=='ha_get_device':
   if 'device_id' in a:out['device']=self.devices[a['device_id']]
   elif 'entity_id' in a:out['device']=next(d for d in self.devices.values() if any(e['entity_id']==a['entity_id'] for e in d['entities']))
   else:out.update(devices=list(self.devices.values()),has_more=False)
  elif name=='ha_list_floors_areas':out['unassigned_areas']=self.catalog
  elif name=='ha_set_device':
   self.writes.append(a)
   if not self.ignore_write:self.devices[a['device_id']]['area_id']=a['area_id']
  elif name=='ha_set_area_or_floor':
   self.writes.append(a)
   if not self.ignore_write:
    if a.get('id'):next(r for r in self.catalog if r['area_id']==a['id'])['name']=a['name']
    else:self.catalog.append({'area_id':'new_room','name':a['name'],'aliases':[]})
  return {'structuredContent':copy.deepcopy(out)}

class RoomTests(unittest.TestCase):
 def setUp(self):
  test_multi_speaker.MultiSpeakerTests.setUp(self)
  self.ha=HA();self.key=self.devices[0]['key']
  self.services=patch('speaker_registry.services',return_value={});self.services.start();self.addCleanup(self.services.stop)
 def view(self,key=None):return read(key or self.key,self.root,self.ha)
 def assign(self,area,key=None):
  key=key or self.key
  return save(key,area,self.view(key)['expected'],self.root,self.ha)
 def test_two_generations_can_share_one_area_without_changing_each_other(self):
  other=self.devices[1]['key']
  self.assign('gabinet',other)
  self.assertEqual(self.ha.devices['b'*32]['area_id'],'gabinet')
  self.assertEqual(self.ha.devices['c'*32]['area_id'],'gabinet')
  self.assertEqual(settings(self.root,other)['device']['room'],'Office')
  self.assertEqual(settings(self.root,self.key)['device']['room'],'gabinet')
 def test_move_updates_canonical_agent_context_and_preserves_preferences(self):
  save_settings(self.root,self.key,{'context':{'speaker':'Własne instrukcje'},'speech':{'speech_end_silence':.9}})
  other=copy.deepcopy(read_json(profile_path(self.root,self.devices[1]['key']),{}))
  self.assign('sypialnia')
  conf=settings(self.root,self.key)
  self.assertEqual(conf['device']['room'],'Bedroom')
  self.assertEqual(conf['context']['speaker'],'Własne instrukcje')
  self.assertEqual(conf['speech']['speech_end_silence'],.9)
  self.assertEqual(read_json(profile_path(self.root,self.devices[1]['key']),{}),other)
  self.assertEqual(read_json(self.root/'device_agent_bindings.json',{})['office']['ha_device_id'],'b'*32)
 def test_unassigned_device_can_be_bound_by_uuid(self):
  self.ha.devices['b'*32]['area_id']=None
  bindings=read_json(self.root/'device_agent_bindings.json',{});del bindings['office'];atomic_json(self.root/'device_agent_bindings.json',bindings)
  self.assertIsNone(self.view()['area_id'])
  self.assign('gabinet')
  self.assertTrue(read_json(profile_path(self.root,self.key),{})['agent_available'])
 def test_display_name_and_technical_area_id_remain_separate(self):
  self.ha.catalog.append({'area_id':'area_7af2','name':'Reading Nook','aliases':[]})
  self.assign('area_7af2')
  binding=read_json(self.root/'device_agent_bindings.json',{})['office']
  self.assertEqual(binding['ha_area_id'],'area_7af2')
  self.assertEqual(binding['ha_device_id'],'b'*32)
  self.assertEqual(settings(self.root,self.key)['device']['room'],'Reading Nook')
  from agent_context import effective
  from speaker_settings import config_root
  self.assertEqual(effective(config_root(self.root,self.key))['current_voice_device']['room'],'Reading Nook')
 def test_missing_display_name_does_not_change_ha_assignment(self):
  self.ha.catalog.append({'area_id':'area_missing_name','name':'','aliases':[]})
  with self.assertRaises(ValueError):self.assign('area_missing_name')
  self.assertEqual(self.ha.writes,[])
 def test_active_device_is_readable_but_cannot_be_moved(self):
  profile=read_json(profile_path(self.root,self.key),{});profile['state']='active';atomic_json(profile_path(self.root,self.key),profile)
  view=self.view();self.assertFalse(view['can_save'])
  with self.assertRaises(ValueError):save(self.key,'sypialnia',view['expected'],self.root,self.ha)
  self.assertEqual(self.ha.writes,[])
 def test_stale_assignment_and_unknown_area_never_write(self):
  view=self.view();self.ha.devices['b'*32]['area_id']='lazienka'
  with self.assertRaises(ValueError):save(self.key,'sypialnia',view['expected'],self.root,self.ha)
  with self.assertRaises(ValueError):self.assign('nonexistent')
  self.assertEqual(self.ha.writes,[])
 def test_failed_ha_readback_does_not_claim_local_change(self):
  self.ha.ignore_write=True
  with self.assertRaises(RuntimeError):self.assign('sypialnia')
  self.assertEqual(settings(self.root,self.key)['device']['room'],'gabinet')
 def test_wrong_uuid_rejects_stale_device_binding(self):
  self.ha.devices['b'*32]['identifiers']=[['cast','different-device']]
  with self.assertRaises(ValueError):self.view()
  self.assertEqual(self.ha.writes,[])
 def test_primary_updates_cast_and_native_assist_without_replacing_native_id(self):
  self.assign('gabinet','primary')
  self.assertEqual(self.ha.devices['a'*32]['area_id'],'gabinet')
  self.assertEqual(self.ha.devices['d'*32]['area_id'],'gabinet')
  self.assertEqual(read_json(self.root/'ha_local_assist.json',{})['device_id'],'a'*32)
  self.assertEqual(settings(self.root,'primary')['device']['room'],'Office')
 def test_area_create_and_rename_keep_existing_ids_aliases_and_membership(self):
  self.ha.catalog[0]['aliases']=['biuro']
  result=save_name('gabinet','Gabinet','Office',self.root,self.ha)
  self.assertEqual(result['area'],{'id':'gabinet','name':'Gabinet','aliases':['biuro']})
  self.assertEqual(self.ha.devices['b'*32]['area_id'],'gabinet')
  self.assertEqual(save_name(None,'Pokój gościnny',None,self.root,self.ha)['area']['id'],'new_room')
  with self.assertRaises(ValueError):save_name(None,'Gabinet',None,self.root,self.ha)
  with self.assertRaises(ValueError):save_name('gabinet','Changed','Office',self.root,self.ha)

class RoomAPITests(unittest.TestCase):
 setUp=test_panel.PanelTests.setUp
 stop=test_panel.PanelTests.stop
 request=test_panel.PanelTests.request
 login=test_panel.PanelTests.login
 def test_room_and_name_routes_require_auth_and_reject_extra_arguments(self):
  body={'speaker_id':'primary','area_id':'gabinet','expected':{}}
  self.assertEqual(self.request('GET','/api/speakers/room?speaker_id=primary')[0],401)
  self.assertEqual(self.request('POST','/api/speakers/room',body,{'X-Mini-Panel':'1'})[0],401)
  headers=self.login()
  self.assertEqual(self.request('POST','/api/speakers/room',{**body,'command':'bad'},headers)[0],400)
  with patch('speaker_rooms.save',return_value={'ok':True}) as write:
   self.assertEqual(self.request('POST','/api/speakers/room',body,headers)[0],200)
   write.assert_called_once_with('primary','gabinet',{},self.root)
  with patch('speaker_rooms.read',return_value={'area_id':'gabinet'}) as get:
   self.assertEqual(self.request('GET','/api/speakers/room?speaker_id=primary',headers=headers)[0],200)
   get.assert_called_once_with('primary',self.root)
  with patch('panel_areas.save_name',return_value={'ok':True}) as write:
   self.assertEqual(self.request('POST','/api/areas/name',{'id':None,'name':'New','expected_name':None},headers)[0],200)
   write.assert_called_once_with(None,'New',None,self.root)
  self.assertEqual(self.request('POST','/api/areas/name',{'id':None,'name':'New','expected_name':None,'extra':True},headers)[0],400)
