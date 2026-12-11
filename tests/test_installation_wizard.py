import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import installation_wizard as wizard
import local_rooms
from panel_data import atomic_json
from device_onboarding import key_for,discovery_identity_conflict

class WizardTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  self.pause=patch('provisioning_control.status',return_value={'safe_for_google_home':True,'paused':True});self.pause.start();self.addCleanup(self.pause.stop)
  self.auth=patch('installation_wizard.ai_ready',return_value=False);self.ready=self.auth.start();self.addCleanup(self.auth.stop)
  self.profile=patch('device_onboarding.profiles',return_value={});self.profile.start();self.addCleanup(self.profile.stop)
 def action(self,action='next',**data):return wizard.command(self.root,{'expected_revision':wizard.status(self.root)['revision'],'action':action,**data})
 def step(self,step,**values):
  value=wizard._load(self.root);value.update(step=step,**values);atomic_json(wizard._path(self.root),value)
 def test_fresh_installation_starts_with_google_home_and_persists_across_refreshes(self):
  self.assertEqual(wizard.status(self.root)['step'],'google_home')
  self.assertEqual(wizard.status(self.root)['revision'],wizard.status(self.root)['revision'])
  with patch('provisioning_control.resume') as resume:
   self.action(confirmed=True)
  resume.assert_called_once_with(self.root,restore=False)
  self.assertEqual(wizard.status(self.root)['step'],'ai')
  self.assertTrue(wizard.status(self.root)['google_home_confirmed'])
 def test_existing_voice_evidence_does_not_complete_a_wizard_that_was_never_run(self):
  with patch('device_onboarding.profiles',return_value={'device':{'id':'device'}}),patch('device_onboarding.transport_verified',return_value=True),patch('speaker_registry.legacy_present',return_value=True):
   state=wizard.status(self.root)
  self.assertTrue(state['required']);self.assertFalse(state['completed']);self.assertEqual(state['step'],'google_home')
 def test_explicit_completion_is_preserved_when_the_dashboard_opens_again(self):
  self.step('finish',completed=True,selected=[key_for('old-device')])
  state=wizard.status(self.root)
  self.assertFalse(state['required']);self.assertTrue(state['completed']);self.assertEqual(state['step'],'finish')
 def test_google_home_step_cannot_advance_without_confirmation_or_network_cleanup(self):
  with self.assertRaises(ValueError):self.action()
  self.pause.stop()
  with patch('provisioning_control.status',return_value={'safe_for_google_home':False}):
   with self.assertRaises(ValueError):self.action(confirmed=True)
 def test_ai_gate_requires_actual_selected_backend_readiness(self):
  self.step('ai')
  with self.assertRaises(ValueError):self.action()
  self.ready.return_value=True;self.assertEqual(self.action()['step'],'discovery')
 def test_selection_rejects_stale_unknown_or_empty_discovery(self):
  self.step('discovery');atomic_json(self.root/'panel_devices.json',{'scanned_at':time.time(),'devices':[{'id':'synthetic-device'}]})
  for selected in ([],['unknown'],[key_for('synthetic-device')]*2):
   with self.assertRaises(ValueError):self.action(selected=selected)
  self.assertEqual(self.action(selected=[key_for('synthetic-device')])['step'],'ha')
 def test_ha_can_be_skipped_without_a_network_call(self):
  self.step('ha')
  with patch('mcp_settings.check') as check:self.assertEqual(self.action(ha_choice='skip')['ha_choice'],'skip')
  check.assert_not_called()
 def test_ha_selected_requires_live_check_and_does_not_skip_on_failure(self):
  self.step('ha')
  with patch('mcp_settings.check',return_value={'ok':False}):
   with self.assertRaises(ValueError):self.action(ha_choice='connect')
  self.assertEqual(wizard.status(self.root)['step'],'ha')
 def test_finish_requires_every_selected_speaker_confirmed_and_cannot_be_forged(self):
  self.step('speakers',selected=['one','two'])
  with patch('installation_wizard._confirmed',side_effect=lambda root,key:key=='one'):
   with self.assertRaises(ValueError):self.action()
  with patch('installation_wizard._confirmed',return_value=True):
   self.assertEqual(self.action()['step'],'finish');self.assertTrue(self.action('finish')['completed'])
 def test_restarted_wizard_requires_a_new_voice_confirmation(self):
  from device_onboarding import profile_path
  key=key_for('device');atomic_json(profile_path(self.root,key),{'id':'device','ip':'10.42.0.32'})
  self.step('speakers',selected=[key],created=time.time())
  proof={'phase':'ready','configuration_ready':True,'confirmed_at':time.time()-30}
  with patch('speaker_setup.status',return_value=proof),patch('device_onboarding.transport_verified',return_value=True):
   self.assertFalse(wizard._confirmed(self.root,key))
   proof['confirmed_at']=time.time()+1;self.assertTrue(wizard._confirmed(self.root,key))
 def test_restart_clears_previous_choices_without_deleting_saved_configuration(self):
  self.step('finish',selected=[key_for('device')],ha_choice='skip',completed=True,google_home_confirmed=True)
  durable=self.root/'saved-settings.json';durable.write_text('{"sentinel":true}')
  result=self.action('restart')
  self.assertEqual(result['step'],'google_home');self.assertEqual(result['selected'],[])
  self.assertEqual(result['ha_choice'],'pending');self.assertFalse(result['completed'])
  self.assertFalse(result['google_home_confirmed']);self.assertEqual(durable.read_text(),'{"sentinel":true}')
 def test_stale_wizard_requests_do_not_overwrite_newer_progress(self):
  with self.assertRaises(ValueError):wizard.command(self.root,{'action':'restart','expected_revision':'old'})
 def test_reset_cast_identity_is_not_silently_reused_by_ip(self):
  atomic_json(self.root/'panel_devices.json',{'scanned_at':time.time(),'devices':[{'id':'new-device','ip':'10.42.0.32'}]})
  self.assertTrue(discovery_identity_conflict({'id':'old-device','ip':'10.42.0.32'},self.root))
  self.assertFalse(discovery_identity_conflict({'id':'new-device','ip':'10.42.0.32'},self.root))

 def test_clicking_a_previous_step_preserves_saved_choices(self):
  self.step('ha',selected=[key_for('synthetic-speaker')],ha_choice='skip')
  result=self.action('goto',target_step='ai')
  self.assertEqual(result['step'],'ai');self.assertEqual(result['selected'],[key_for('synthetic-speaker')]);self.assertEqual(result['ha_choice'],'skip')
 def test_clicking_a_future_or_unknown_step_cannot_skip_validation(self):
  self.step('ai')
  for target in ('ai','finish','unknown'):
   with self.assertRaises(ValueError):self.action('goto',target_step=target)
  self.assertEqual(wizard.status(self.root)['step'],'ai')
 def test_finished_wizard_requires_restart_before_navigation(self):
  self.step('finish',completed=True)
  for action,data in [('goto',{'target_step':'ai'}),('back',{}),('next',{})]:
   with self.assertRaises(ValueError):self.action(action,**data)
  self.assertTrue(wizard.status(self.root)['completed'])
  result=self.action('restart');self.assertFalse(result['completed']);self.assertEqual(result['step'],'google_home')

 def test_ha_step_waits_for_room_mapping_before_voice_preparation(self):
  self.step('ha')
  atomic_json(self.root.parent/'runtime/local_room_ha.json',{'phase':'applying'})
  with patch('mcp_settings.check') as check:
   with self.assertRaises(ValueError):self.action(ha_choice='connect')
  check.assert_not_called();self.assertEqual(wizard.status(self.root)['step'],'ha')


class LocalRoomTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  self.p=patch('device_onboarding.profiles',return_value={});self.p.start();self.addCleanup(self.p.stop)
 def save(self,action,**data):return local_rooms.save(self.root,{'action':action,'expected_revision':local_rooms.snapshot(self.root)['revision'],**data})
 def test_rooms_can_be_created_and_renamed_without_ha_and_keep_the_same_identity(self):
  with patch('panel_areas.areas') as ha:
   room=self.save('create',name='Synthetic study')['rooms'][0]
   renamed=self.save('rename',room_id=room['id'],name='Synthetic office')['rooms'][0]
  self.assertEqual(renamed['id'],room['id']);ha.assert_not_called()
 def test_stale_local_updates_and_duplicate_names_are_rejected(self):
  self.save('create',name='Synthetic room')
  with self.assertRaises(ValueError):self.save('create',name='synthetic ROOM')
  with self.assertRaises(ValueError):local_rooms.save(self.root,{'action':'create','name':'Other','expected_revision':'old'})
 def test_unmapped_assignment_never_calls_ha_and_is_not_inferred_from_names(self):
  room=self.save('create',name='Synthetic room')['rooms'][0]
  speaker={'driver':'managed','speaker_id':'key','discovery_id':'cast-uuid'}
  with patch('speaker_registry.resolve',return_value=speaker),patch('speaker_rooms.save') as ha:
   self.save('assign',speaker_id='key',room_id=room['id'])
  ha.assert_not_called();self.assertEqual(local_rooms.room_for('cast-uuid',self.root)['id'],room['id'])
 def test_mapping_checks_real_area_id_and_does_not_rename_ha_rooms(self):
  room=self.save('create',name='Local label')['rooms'][0]
  with patch('panel_areas.areas',return_value=[{'id':'area-stable-id','name':'Actual HA name'}]):
   mapped=self.save('map',room_id=room['id'],ha_area_id='area-stable-id')['rooms'][0]
  self.assertEqual(mapped['name'],'Local label');self.assertEqual(mapped['ha_area_id'],'area-stable-id')
  self.assertEqual(mapped['ha_name'],'Actual HA name')
 def test_display_name_can_be_saved_before_a_managed_profile_exists(self):
  ident='cast-uuid';key=key_for(ident)
  speaker={'driver':'managed','speaker_id':key,'discovery_id':ident,'name':'Original','room':'','ip':'10.42.0.32','status':'discovered'}
  with patch('speaker_registry.resolve',return_value=speaker):self.save('speaker_name',speaker_id=key,name='Local display name')
  saved=json.loads((self.root.parent/'runtime/speaker_preferences'/(key+'.json')).read_text())
  self.assertEqual(saved['name'],'Local display name');self.assertEqual(speaker['discovery_id'],ident)
 def test_failed_ha_readback_does_not_save_a_local_assignment_as_success(self):
  room=self.save('create',name='Synthetic')['rooms'][0]
  with patch('panel_areas.areas',return_value=[{'id':'area-id','name':'HA room'}]):self.save('map',room_id=room['id'],ha_area_id='area-id')
  speaker={'driver':'managed','speaker_id':'key','discovery_id':'cast-uuid','profile_ready':True,'name':'Synthetic speaker'}
  with patch('speaker_registry.resolve',return_value=speaker),patch('device_onboarding.manager_ready',return_value=True),patch('panel_areas.areas',return_value=[{'id':'area-id','name':'HA room'}]):
   pending=self.save('assign',speaker_id='key',room_id=room['id'])
  self.assertTrue(pending['ha_mapping']['busy'])
  from local_room_ha import run
  with patch('local_room_ha._apply',side_effect=RuntimeError),patch('local_room_ha._resume',return_value=[]):
   run(self.root,pending['ha_mapping']['id'])
  self.assertEqual(local_rooms.snapshot(self.root)['ha_mapping']['phase'],'failed')
  self.assertEqual(local_rooms.snapshot(self.root)['assignments'],{})

 def test_assigned_rooms_cannot_be_deleted_until_unassigned(self):
  room=self.save('create',name='Synthetic')['rooms'][0]
  atomic_json(local_rooms._path(self.root),{'rooms':[room],'assignments':{'speaker':room['id']}})
  with self.assertRaises(ValueError):self.save('delete',room_id=room['id'])
