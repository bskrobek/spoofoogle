import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from device_onboarding import key_for,profile_path,profiles
from panel_data import atomic_json,read_json
from speaker_retirement import remove,retired

class SpeakerRetirementTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  self.old='old-cast-identity';self.new='new-cast-identity';self.key=key_for(self.old);self.newkey=key_for(self.new)
  for ident,state in ((self.old,'checked'),(self.new,'active')):
   atomic_json(profile_path(self.root,key_for(ident)),{'id':ident,'key':key_for(ident),'name':ident,'ip':'10.42.0.32','mac':'02:00:00:00:00:10','model':'Google Nest Mini','state':state,'desired_mode':'agent' if state=='active' else None})
  atomic_json(self.root.parent/'runtime/device_manager.json',{'running':True,'active_keys':[self.newkey]})
  atomic_json(self.root/'panel_devices.json',{'scanned_at':time.time(),'devices':[{'id':self.new,'ip':'10.42.0.32'}]})
 def test_removing_old_uuid_does_not_stop_or_change_new_active_uuid_with_same_mac(self):
  before=profile_path(self.root,self.newkey).read_bytes()
  with patch('subprocess.Popen') as launch:result=remove(self.root,{'speaker_id':self.key,'expected_id':self.old})
  self.assertTrue(result['removed']);launch.assert_not_called()
  self.assertEqual(profile_path(self.root,self.newkey).read_bytes(),before)
  self.assertEqual(read_json(self.root.parent/'runtime/device_manager.json',{})['active_keys'],[self.newkey])
  self.assertNotIn(self.old,profiles(self.root));self.assertIn(self.new,profiles(self.root))
  self.assertTrue(retired(self.root,self.key))
  self.assertTrue(list((self.root.parent/'runtime/retired_speakers'/self.key).glob('*/profile.json')))
 def test_active_speaker_cannot_be_removed_and_is_not_marked_retired(self):
  with self.assertRaises(ValueError):remove(self.root,{'speaker_id':self.newkey,'expected_id':self.new})
  self.assertFalse(retired(self.root,self.newkey))
 def test_local_name_preferences_are_archived_with_the_removed_identity(self):
  p=self.root.parent/'runtime/speaker_preferences'/(self.key+'.json');atomic_json(p,{'name':'Old local alias'})
  remove(self.root,{'speaker_id':self.key,'expected_id':self.old})
  self.assertFalse(p.exists())
  archived=list((self.root.parent/'runtime/retired_speakers'/self.key).glob('*/preferences.json'))
  self.assertEqual(len(archived),1);self.assertEqual(read_json(archived[0],{})['name'],'Old local alias')
 def test_global_settings_ignore_preferences_recreated_for_a_retired_profile(self):
  remove(self.root,{'speaker_id':self.key,'expected_id':self.old})
  atomic_json(self.root.parent/'runtime/speaker_preferences'/(self.key+'.json'),{'name':'Stale alias'})
  from speaker_settings import save
  result=save(self.root,'all',{'context':{'shared':'Synthetic household context'}})
  self.assertEqual(result['context']['shared'],'Synthetic household context')
 def test_identity_change_requires_new_confirmation(self):
  with self.assertRaises(ValueError):remove(self.root,{'speaker_id':self.key,'expected_id':self.new})
  self.assertTrue(profile_path(self.root,self.key).exists())
 def test_active_setup_cannot_be_removed_even_if_profile_is_checked(self):
  atomic_json(self.root.parent/'runtime/speaker_setup'/self.key/'state.json',{'phase':'capturing','updated':time.time()})
  with self.assertRaises(ValueError):remove(self.root,{'speaker_id':self.key,'expected_id':self.old})
 def test_profile_resurrected_by_a_stale_supervisor_write_remains_retired(self):
  profile=read_json(profile_path(self.root,self.key),{})
  remove(self.root,{'speaker_id':self.key,'expected_id':self.old});atomic_json(profile_path(self.root,self.key),profile)
  self.assertNotIn(self.old,profiles(self.root))
  from device_manager import Supervisor
  with self.assertRaises(ValueError):Supervisor(self.root).start(self.key,'agent')
