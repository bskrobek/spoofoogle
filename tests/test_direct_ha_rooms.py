import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import local_rooms
from panel_data import read_json,atomic_json

class DirectHaRoomTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)/'app';self.root.mkdir()
  self.speaker={'driver':'managed','speaker_id':'synthetic-key','discovery_id':'synthetic-cast','name':'Synthetic speaker'}
  for target,value in [('speaker_registry.resolve',self.speaker),('device_onboarding.manager_ready',True),('device_onboarding.profiles',{})]:
   p=patch(target,return_value=value);p.start();self.addCleanup(p.stop)
 def save(self,**values):
  return local_rooms.save(self.root,{'action':'assign_ha','speaker_id':'synthetic-key','ha_area_id':'area-study','expected_revision':local_rooms.snapshot(self.root)['revision'],**values})
 def test_direct_selection_queues_verified_assignment_without_claiming_success(self):
  with patch('panel_areas.areas',return_value=[{'id':'area-study','name':'Study'}]):result=self.save()
  self.assertTrue(result['ha_mapping']['busy'])
  self.assertEqual(result['ha_mapping']['ha_area_id'],'area-study')
  self.assertEqual(result['assignments'],{})
  self.assertEqual(len(result['rooms']),1)
  self.assertTrue(result['rooms'][0]['ha_managed'])
  job=read_json(self.root.parent/'runtime/local_room_ha.json',{})
  self.assertEqual(job['action'],'assign')
  self.assertEqual(job['speakers'][0]['id'],'synthetic-cast')
  self.assertEqual(job['revision'],result['revision'])
 def test_existing_mapping_is_reused_and_local_rooms_are_preserved(self):
  atomic_json(local_rooms._path(self.root),{'rooms':[{'id':'local','name':'Study'},{'id':'linked','name':'Existing','ha_area_id':'area-study'}],'assignments':{'another-cast':'local'}})
  with patch('panel_areas.areas',return_value=[{'id':'area-study','name':'Study'}]):result=self.save()
  self.assertEqual(len(result['rooms']),2)
  self.assertEqual(result['ha_mapping']['room_id'],'linked')
  self.assertEqual(result['assignments'],{'another-cast':'local'})
 def test_same_name_does_not_convert_an_unmapped_room_or_its_other_speakers(self):
  atomic_json(local_rooms._path(self.root),{'rooms':[{'id':'local','name':'Study'}],'assignments':{'another-cast':'local'}})
  with patch('panel_areas.areas',return_value=[{'id':'area-study','name':'Study'}]):result=self.save()
  self.assertNotEqual(result['ha_mapping']['room_id'],'local')
  self.assertNotIn('ha_area_id',result['rooms'][0])
  self.assertEqual(len({r['name'].casefold() for r in result['rooms']}),2)
 def test_missing_ha_room_leaves_local_state_untouched(self):
  before=local_rooms.snapshot(self.root)
  with patch('panel_areas.areas',return_value=[]):
   with self.assertRaises(ValueError):self.save()
  self.assertEqual(local_rooms.snapshot(self.root),before)
 def test_queue_failure_removes_only_the_new_internal_room(self):
  before=local_rooms.snapshot(self.root)
  with patch('panel_areas.areas',return_value=[{'id':'area-study','name':'Study'}]),patch('local_room_ha.request',side_effect=ValueError('not ready')):
   with self.assertRaises(ValueError):self.save()
  self.assertEqual(local_rooms.snapshot(self.root),before)
 def test_stale_settings_do_not_queue_ha_changes(self):
  with patch('local_room_ha.request') as request:
   with self.assertRaises(ValueError):self.save(expected_revision='stale')
  request.assert_not_called()

 def test_internal_name_collision_does_not_change_the_spoken_ha_room_name(self):
  atomic_json(local_rooms._path(self.root),{'rooms':[{'id':'ha-link','name':'Study (HA 1)','ha_name':'Study','ha_area_id':'area-study','ha_managed':True}],'assignments':{'synthetic-cast':'ha-link'}})
  self.assertEqual(local_rooms.room_for('synthetic-cast',self.root)['name'],'Study')
