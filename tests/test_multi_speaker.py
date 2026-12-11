import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch,Mock
from panel_data import atomic_json
from speaker_registry import speakers
from speaker_settings import settings,save,config_root
from device_onboarding import key_for,profile_path,storage
from device_manager import Supervisor,primary_command
from device_test_worker import ports_for
from speaker_ha_binding import select_device
class MultiSpeakerTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  (self.root/'voice_device.json').write_text(json.dumps({'name':'Bathroom','room':'łazienka','ip_address':'192.168.50.53','cast_entity_id':'media_player.synthetic_bathroom','private':'DO_NOT_RETURN'}))
  (self.root/'ha_local_assist.json').write_text(json.dumps({'enabled':True,'agent_id':'conversation.home_assistant','device_id':'a'*32}))
  (self.root/'speech_preferences.json').write_text(json.dumps({'speech_end_silence':.8}))
  (self.root/'agent_preferences.json').write_text(json.dumps({'reasoning_effort':'low','reply_style':'concise'}))
  (self.root/'privacy.json').write_text(json.dumps({'save_recordings':False,'save_transcripts':True,'transcript_until':0}))
  (self.root/'linux_network.json').write_text(json.dumps({'interface':'ens18','local_ip':'192.168.50.56','mini_ip':'192.168.50.53','mini_mac':'02:00:00:00:00:10','router_ip':'192.168.50.1','router_mac':'02:00:00:00:00:01'}))
  self.devices=[];bindings={}
  for ident,ip,model,mac,room in [('office','192.168.50.32','Google Nest Mini','aa:bb:cc:dd:ee:10','gabinet'),('second-gen1','192.168.50.31','Google Home Mini','aa:bb:cc:dd:ee:12','sypialnia')]:
   key=key_for(ident)
   profile={'id':ident,'key':key,'ip':ip,'name':ident,'model':model,'mac':mac,'room':room,'state':'checked','checked_at':time.time(),'agent_available':True}
   atomic_json(profile_path(self.root,key),profile);self.devices.append(profile)
   bindings[ident]={'room':room,'ha_device_id':'b'*32 if ident=='office' else 'c'*32,'expected_mac':mac,'cast_entity_id':'media_player.synthetic_'+ident}
  atomic_json(self.root/'device_agent_bindings.json',bindings)
  atomic_json(self.root/'panel_devices.json',{'scanned_at':time.time(),'devices':[{**d,'port':8009} for d in self.devices]})
  atomic_json(self.root.parent/'runtime/device_manager.json',{'running':True,'updated':time.time()})
 def test_identical_status_schema_for_both_generations(self):
  for profile in self.devices:
   profile['state']='active';atomic_json(profile_path(self.root,profile['key']),profile)
  active={name:{'state':'active'} for name in ('mini-voice.service','mini-network.service','mini-panel.service')}
  data=speakers(self.root,active)
  self.assertEqual(len(data),3)
  self.assertEqual({d['runtime_status_label'] for d in data},{'Proces uruchomiony'})
  self.assertEqual({d['status'] for d in data},{'active'})
  self.assertTrue(all(d['status_label']=='Wymaga przygotowania' for d in data if d['driver']=='managed'))
  self.assertTrue(all(set(d)==set(data[0]) for d in data))
  self.assertEqual({d['generation'] for d in data},{1,2})
 def test_settings_are_isolated_and_defaults_propagate(self):
  key=self.devices[0]['key'];other=self.devices[1]['key']
  save(self.root,key,{'speech':{'speech_end_silence':1.0},'agent':{'reply_style':'normal'}})
  self.assertEqual(settings(self.root,key)['speech']['speech_end_silence'],1.0)
  self.assertEqual(settings(self.root,'primary')['speech']['speech_end_silence'],.8)
  save(self.root,'all',{'speech':{'speech_end_silence':.9},'agent':{'reasoning_effort':'high'}})
  self.assertEqual(settings(self.root,'primary')['speech']['speech_end_silence'],.9)
  self.assertEqual(settings(self.root,other)['speech']['speech_end_silence'],.9)
  self.assertEqual(settings(self.root,key)['speech']['speech_end_silence'],1.0)
  self.assertEqual(settings(self.root,key)['agent']['reasoning_effort'],'high')
  self.assertEqual(settings(self.root,key)['agent']['reply_style'],'normal')
 def test_voice_commands_use_the_same_defaults_and_per_speaker_overrides(self):
  from mini_timers import parse
  key,other=(p['key'] for p in self.devices)
  shared={'pl':{'phrases':{'timer_list':['domowe odliczanie']}}}
  save(self.root,'all',{'speech':{'voice_command_profiles':shared}})
  own={'pl':{'phrases':{'timer_list':['moje odliczanie']}}}
  before=settings(self.root,key)['revision']
  saved=save(self.root,key,{'speech':{'voice_command_profiles':own},'expected_revision':before})
  self.assertEqual(parse('moje odliczanie',config_root(self.root,key)),('list',{}))
  self.assertIsNone(parse('moje odliczanie',config_root(self.root,other)))
  self.assertEqual(parse('domowe odliczanie',config_root(self.root,other)),('list',{}))
  self.assertEqual(settings(self.root,key)['voice_commands']['custom']['timer_list'],['moje odliczanie'])
  with self.assertRaises(ValueError):save(self.root,key,{'speech':{'voice_command_profiles':{}},'expected_revision':before})
 def test_invalid_voice_command_does_not_partially_replace_saved_settings(self):
  key=self.devices[0]['key'];before=settings(self.root,key)
  bad={'pl':{'phrases':{'ha_sync':['wycisz timer']}}}
  with self.assertRaises(ValueError):save(self.root,key,{'speech':{'voice_command_profiles':bad},'expected_revision':before['revision']})
  self.assertEqual(settings(self.root,key)['revision'],before['revision'])
 def test_ha_sources_and_live_files_do_not_cross(self):
  for key,expected in [('primary','a'*32),(self.devices[0]['key'],'b'*32),(self.devices[1]['key'],'c'*32)]:
   app=config_root(self.root,key)
   self.assertEqual(json.loads((app/'ha_local_assist.json').read_text())['device_id'],expected)
  self.assertEqual(json.loads((self.root/'voice_device.json').read_text())['private'],'DO_NOT_RETURN')
  self.assertTrue((self.root/'speech_preferences.json').is_symlink())
 def test_diagnostics_are_independent_and_room_is_from_ha(self):
  key=self.devices[0]['key']
  save(self.root,key,{'diagnostics_enabled':False})
  self.assertFalse(settings(self.root,key)['diagnostics_enabled'])
  self.assertTrue(settings(self.root,'primary')['diagnostics_enabled'])
  for project in (self.root.parent,self.root.parent/'runtime/device_agents'/self.devices[0]['key']):
   (project/'logs').mkdir(parents=True,exist_ok=True);(project/'logs/transcript_diagnostics.jsonl').write_text('synthetic')
  save(self.root,self.devices[0]['key'],{'diagnostics_enabled':False})
  self.assertTrue((self.root.parent/'logs/transcript_diagnostics.jsonl').exists())
  self.assertFalse((self.root.parent/'runtime/device_agents'/self.devices[0]['key']/'logs/transcript_diagnostics.jsonl').exists())
  with self.assertRaises(ValueError):save(self.root,key,{'room':'other-room'})
 def test_reset_restores_inheritance_without_losing_name(self):
  key=self.devices[0]['key'];save(self.root,key,{'name':'Biuro','agent':{'reasoning_effort':'high'}})
  save(self.root,key,{'inherit':True})
  self.assertEqual(settings(self.root,key)['device']['name'],'Biuro')
  self.assertEqual(settings(self.root,key)['agent']['reasoning_effort'],'low')
  self.assertTrue(settings(self.root,key)['inherited'])
 def test_regular_refresh_does_not_rewrite_unchanged_files(self):
  app=config_root(self.root,'primary');before=(app/'speech_preferences.json').stat().st_mtime_ns
  config_root(self.root,'primary')
  self.assertEqual(before,(app/'speech_preferences.json').stat().st_mtime_ns)
 def test_supervisor_runs_gen1_and_gen2_and_stops_only_selected(self):
  processes=[]
  def launch(*args,**kwargs):
   process=Mock();process.poll.return_value=None;process.returncode=None;processes.append(process);return process
  supervisor=Supervisor(self.root)
  for profile in self.devices:
   profile['state']='queued';atomic_json(profile_path(self.root,profile['key']),profile)
  macs={p['ip']:p['mac'] for p in self.devices}
  with patch('device_manager.subprocess.Popen',side_effect=launch),patch('device_manager.neighbor',side_effect=lambda ip,**kwargs:macs[ip]):
   supervisor.start(self.devices[0]['key'],'agent');supervisor.start(self.devices[1]['key'],'agent')
   self.assertEqual(len(supervisor.workers),2)
   supervisor.stop(self.devices[0]['key'])
  processes[0].terminate.assert_called_once();processes[1].terminate.assert_not_called()
 def test_ports_are_unique_for_simultaneous_generations(self):
  ports=[ports_for(d) for d in self.devices]
  self.assertNotEqual(ports[0][0],ports[1][0]);self.assertNotEqual(ports[0][1],ports[1][1])
 def test_primary_adapter_cannot_control_other_services(self):
  self.assertEqual(primary_command('start_primary'),['systemctl','start','mini-voice.service','mini-network.service'])
  self.assertEqual(primary_command('restart_primary'),['systemctl','restart','mini-voice.service','mini-network.service'])
  self.assertEqual(primary_command('stop_primary'),['systemctl','stop','mini-network.service','mini-voice.service'])
  for action in ['stop ssh','reboot','daemon-reload']:
   with self.assertRaises(ValueError):primary_command(action)
 def test_ha_binding_requires_exact_identity_not_similar_name(self):
  rows=[{'id':'d'*32,'name':'Office','area_id':'gabinet','identifiers':[['cast','aabb-ccdd']],'entities':[{'platform':'cast','entity_id':'media_player.synthetic'}]}]
  self.assertEqual(select_device(rows,'aabbccdd')[1],'media_player.synthetic')
  with self.assertRaises(ValueError):select_device(rows,'different-id')

 def test_household_context_propagates_without_overwriting_speaker_facts(self):
  office,other=[p['key'] for p in self.devices]
  save(self.root,'all',{'context':{'shared':'Domownicy: Alex. Odpowiadaj po polsku.'}})
  save(self.root,office,{'context':{'speaker':'To głośnik do pracy; odpowiedzi mają być krótkie.'}})
  for key in ('primary',office,other):
   self.assertIn('Alex',settings(self.root,key)['context']['shared'])
  self.assertEqual(settings(self.root,'primary')['context']['speaker'],'')
  self.assertEqual(settings(self.root,other)['context']['speaker'],'')
  save(self.root,'all',{'context':{'shared':'Nowe wspólne informacje'}})
  self.assertEqual(settings(self.root,office)['context'],{'shared':'Nowe wspólne informacje','speaker':'To głośnik do pracy; odpowiedzi mają być krótkie.'})
  save(self.root,'all',{'context':{'shared':''}})
  self.assertEqual(settings(self.root,office)['context']['shared'],'')
  self.assertIn('pracy',settings(self.root,office)['context']['speaker'])

 def test_context_scope_and_limits_are_enforced(self):
  from agent_context import validate
  office=self.devices[0]['key']
  for key,context in [('all',{'speaker':'wrong'}),(office,{'shared':'wrong'})]:
   with self.assertRaises(ValueError):save(self.root,key,{'context':context})
  for value in (None,{'shared':123},{'shared':'x'*6001},{'speaker':'x'*3001},{'speaker':'bad'+chr(0)},{'unknown':'value'}):
   with self.assertRaises(ValueError):validate(value)
  self.assertEqual(validate({'shared':'  Polski tekst\nNowa linia  '}),{'shared':'Polski tekst\nNowa linia','speaker':''})

 def test_inherit_clears_only_local_context(self):
  office=self.devices[0]['key']
  save(self.root,'all',{'context':{'shared':'Wspólna wiedza'}})
  save(self.root,office,{'context':{'speaker':'Lokalna wskazówka'}})
  save(self.root,office,{'inherit':True})
  self.assertEqual(settings(self.root,office)['context'],{'shared':'Wspólna wiedza','speaker':''})


 def test_panel_reads_backend_edits_without_overwriting_them(self):
  app=config_root(self.root,'primary')
  atomic_json(app/'agent_context.json',{'shared':'Edited in backend','speaker':'Direct speaker context'})
  before=(app/'agent_context.json').read_bytes()
  self.assertEqual(settings(self.root,'primary')['context']['shared'],'Edited in backend')
  self.assertEqual((app/'agent_context.json').read_bytes(),before)

 def test_stale_form_cannot_overwrite_newer_configuration(self):
  before=settings(self.root,'primary')['revision']
  save(self.root,'primary',{'agent':{'reply_style':'normal'},'expected_revision':before})
  with self.assertRaisesRegex(ValueError,'zmieniły'):
   save(self.root,'primary',{'context':{'speaker':'stale'},'expected_revision':before})
  self.assertEqual(settings(self.root,'primary')['context']['speaker'],'')
  self.assertEqual(settings(self.root,'primary')['agent']['reply_style'],'normal')

 def test_saved_values_are_read_back_and_normalized(self):
  office=self.devices[0]['key'];result=save(self.root,office,{'context':{'speaker':'  Specific info  '}})
  self.assertEqual(result['context']['speaker'],'Specific info')
  self.assertEqual(result['revision'],settings(self.root,office)['revision'])
  self.assertEqual(result['runtime']['state'],'unconfirmed')
  audit=(self.root.parent/'logs/configuration_changes.json').read_text()
  self.assertNotIn('Specific info',audit)
  self.assertIn(result['revision'],audit)

 def test_effective_context_exposes_real_instructions_and_safe_device_fields(self):
  workspace=self.root/'voice_agent';workspace.mkdir();(workspace/'AGENTS.md').write_text('Shared instructions')
  result=settings(self.root,'primary')
  self.assertTrue(result['system_instructions'].startswith('Shared instructions\n\nOdpowiadaj po polsku (pl),'))
  self.assertEqual(result['automatic_context']['room'],'łazienka')
  self.assertNotIn('private',result['automatic_context'])
  self.assertIn('Shared instructions',settings(self.root,'all')['system_instructions'])
  (workspace/'AGENTS.md').write_text('Updated shared instructions')
  self.assertIn('Updated shared instructions',settings(self.root,'primary')['system_instructions'])

 def test_observer_confirms_revision_and_detects_pending_or_old_program(self):
  from configuration_contract import Observer,describe,runtime_status,build_id
  app=config_root(self.root,'primary');observer=Observer(app)
  self.addCleanup(observer.close)
  revision=describe(app)['revision'];build=build_id(app)
  self.assertEqual(runtime_status(app,revision,build)['state'],'ready')
  self.assertEqual(runtime_status(app,'f'*64,build)['state'],'pending')
  self.assertEqual(runtime_status(app,revision,'other-build')['state'],'restart_required')
  observer.observe(used=True)
  self.assertEqual(runtime_status(app,revision,build)['last_used_revision'],revision)
  atomic_json(app/'agent_context.json',{'shared':'New config'})
  self.assertEqual(runtime_status(app,describe(app)['revision'],build)['state'],'pending')
  observer.observe()
  self.assertEqual(runtime_status(app,describe(app)['revision'],build)['state'],'ready')
  self.assertEqual(runtime_status(app,describe(app)['revision'],build)['last_used_revision'],revision)
  observer.close()
  self.assertEqual(runtime_status(app,describe(app)['revision'],build)['state'],'unconfirmed')

 def test_invalid_backend_preferences_are_not_silently_displayed_as_defaults(self):
  app=config_root(self.root,'primary');atomic_json(app/'agent_preferences.json',{'reply_style':'invalid'})
  with self.assertRaises(ValueError):settings(self.root,'primary')


 def test_house_context_is_the_actual_shared_instruction_section(self):
  from agent_context import SHARED_BOUNDARY,load,instructions
  workspace=self.root/'voice_agent';workspace.mkdir()
  (workspace/'AGENTS.md').write_text('Existing household rules\n\n'+SHARED_BOUNDARY+'\nTechnical references')
  before=settings(self.root,'all')
  self.assertEqual(before['context']['shared'],'Existing household rules')
  self.assertEqual(before['context_source'],'voice_agent/AGENTS.md')
  office=self.devices[0]['key']
  save(self.root,office,{'context':{'speaker':'Office-specific'}})
  save(self.root,'all',{'context':{'shared':'Updated real household rules'}})
  self.assertTrue(instructions(self.root).startswith('Updated real household rules\n\n'))
  self.assertTrue(instructions(self.root).endswith('Technical references'))
  self.assertEqual(settings(self.root,office)['context'],{'shared':'Updated real household rules','speaker':'Office-specific'})
  (workspace/'AGENTS.md').write_text('Direct backend edit\n\n'+SHARED_BOUNDARY+'\nTechnical references')
  self.assertEqual(settings(self.root,'all')['context']['shared'],'Direct backend edit')
  save(self.root,'all',{'context':{'shared':''}})
  self.assertEqual(settings(self.root,'all')['context']['shared'],'')
  self.assertIn('Technical references',instructions(self.root))


 def test_managed_restart_waits_for_exit_and_keeps_other_speaker_running(self):
  processes=[]
  def launch(*args,**kwargs):
   process=Mock();process.poll.return_value=None;process.returncode=None;processes.append(process);return process
  supervisor=Supervisor(self.root);first,second=self.devices
  macs={p['ip']:p['mac'] for p in self.devices}
  for profile in self.devices:
   profile['state']='queued';atomic_json(profile_path(self.root,profile['key']),profile)
  with patch('device_manager.subprocess.Popen',side_effect=launch),patch('device_manager.neighbor',side_effect=lambda ip,**kwargs:macs[ip]):
   supervisor.start(first['key'],'agent');supervisor.start(second['key'],'agent')
   supervisor.restart(first['key']);supervisor.tick()
   self.assertEqual(len(processes),2)
   self.assertEqual(json.loads(profile_path(self.root,first['key']).read_text())['state'],'restarting')
   processes[0].poll.return_value=0;processes[0].returncode=0;supervisor.tick()
   self.assertEqual(len(processes),3);self.assertEqual(len(supervisor.workers),2)
   self.assertIs(supervisor.workers[first['key']]['process'],processes[2])
   processes[1].terminate.assert_not_called()
   self.assertEqual(json.loads(profile_path(self.root,first['key']).read_text())['state'],'starting')

 def test_stop_cancels_pending_restart(self):
  profile=self.devices[0];profile['state']='queued';atomic_json(profile_path(self.root,profile['key']),profile)
  process=Mock();process.poll.return_value=None;process.returncode=None
  supervisor=Supervisor(self.root)
  with patch('device_manager.subprocess.Popen',return_value=process) as launch,patch('device_manager.neighbor',return_value=profile['mac']):
   supervisor.start(profile['key'],'agent');supervisor.restart(profile['key']);supervisor.stop(profile['key'])
   process.poll.return_value=0;process.returncode=0;supervisor.tick()
   self.assertEqual(launch.call_count,1);self.assertEqual(supervisor.workers,{})

 def test_active_managed_speakers_expose_restart(self):
  for profile in self.devices:
   profile['state']='active';atomic_json(profile_path(self.root,profile['key']),profile)
  data=speakers(self.root,{name:{'state':'active'} for name in ('mini-voice.service','mini-network.service')})
  self.assertTrue(all(item['actions']['restart'] for item in data))


 def test_restart_rejects_changed_mac_without_launching_another_agent(self):
  profile=self.devices[0];profile['state']='queued';atomic_json(profile_path(self.root,profile['key']),profile)
  process=Mock();process.poll.return_value=None;process.returncode=None;supervisor=Supervisor(self.root)
  with patch('device_manager.subprocess.Popen',return_value=process) as launch,patch('device_manager.neighbor',return_value=profile['mac']) as neighbor:
   supervisor.start(profile['key'],'agent');supervisor.restart(profile['key'])
   neighbor.return_value='aa:bb:cc:dd:ee:ff';process.poll.return_value=0;process.returncode=0;supervisor.tick()
   self.assertEqual(launch.call_count,1);self.assertEqual(supervisor.workers,{})
   self.assertEqual(json.loads(profile_path(self.root,profile['key']).read_text())['state'],'failed')


 def test_restart_request_is_scoped_and_rejects_duplicate_restart(self):
  from device_onboarding import request
  profile=self.devices[0];profile['state']='active';atomic_json(profile_path(self.root,profile['key']),profile)
  with patch('device_onboarding.manager_ready',return_value=True),patch('device_onboarding.transport_verified',return_value=True):
   result=request('restart_agent',profile['id'],self.root)
   self.assertEqual(result['state'],'restarting')
   jobs=list(storage(self.root,'device_requests').glob('*.json'))
   self.assertEqual(len(jobs),1)
   self.assertEqual(json.loads(jobs[0].read_text())['key'],profile['key'])
   self.assertEqual(json.loads(jobs[0].read_text())['action'],'restart_agent')
   with self.assertRaises(ValueError):request('restart_agent',profile['id'],self.root)


 def test_firmware_metadata_comes_from_discovery_and_is_the_same_for_both_generations(self):
  items=[{**d,'firmware':{'cast_version':'3.78.synthetic','build_number':'123456','checked_at':time.time(),'secret':'private-value'}} for d in self.devices]
  atomic_json(self.root/'panel_devices.json',{'scanned_at':time.time(),'devices':items})
  result=speakers(self.root,{})
  for item in result:
   if item['driver']=='managed':
    self.assertEqual(item['firmware']['cast_version'],'3.78.synthetic')
    self.assertEqual(item['firmware']['build_number'],'123456')
    self.assertNotIn('secret',item['firmware'])


 def test_assistant_presentation_defaults_and_speaker_override_stay_separate(self):
  first,second=self.devices[0]['key'],self.devices[1]['key']
  save(self.root,'all',{'agent':{'assistant_name':'Astra','grammatical_gender':'feminine','temperature_unit':'fahrenheit','time_format':'12h','timezone':'Europe/Warsaw'}})
  save(self.root,first,{'agent':{'assistant_name':'Nova','timezone':'UTC'}})
  self.assertEqual(settings(self.root,first)['agent']['assistant_name'],'Nova')
  self.assertEqual(settings(self.root,second)['agent']['assistant_name'],'Astra')
  self.assertEqual(settings(self.root,first)['agent']['temperature_unit'],'fahrenheit')
  self.assertEqual(settings(self.root,second)['agent']['timezone'],'Europe/Warsaw')
  before=settings(self.root,first)
  with self.assertRaises(ValueError):save(self.root,first,{'agent':{'timezone':'Invalid/Zone'},'expected_revision':before['revision']})
  self.assertEqual(settings(self.root,first)['revision'],before['revision'])

 def test_instruction_edits_are_shared_revision_checked_and_preserve_other_languages(self):
  first,second=self.devices[0]['key'],self.devices[1]['key']
  before=settings(self.root,'all')
  save(self.root,'all',{'context':{'instruction_overrides':{'pl':'Własna instrukcja PL'}},'expected_revision':before['revision']})
  for key in (first,second):self.assertIn('Własna instrukcja PL',settings(self.root,key)['system_instructions'])
  with self.assertRaises(ValueError):save(self.root,'all',{'context':{'instruction_overrides':{'pl':'stale edit'}},'expected_revision':before['revision']})
  with self.assertRaises(ValueError):save(self.root,first,{'context':{'instruction_overrides':{'pl':'speaker override forbidden'}}})
  save(self.root,'all',{'context':{'instruction_overrides':{'en':'Custom EN'}}})
  self.assertEqual(settings(self.root,'all')['context']['instruction_overrides'],{'pl':'Własna instrukcja PL','en':'Custom EN'})
  save(self.root,'all',{'context':{'instruction_overrides':{'pl':None}}})
  current=settings(self.root,'all')
  self.assertEqual(current['instruction_editor']['source'],'factory');self.assertEqual(current['context']['instruction_overrides']['en'],'Custom EN')

if __name__=='__main__':unittest.main()
