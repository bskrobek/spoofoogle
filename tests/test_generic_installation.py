import importlib.util,json,pwd,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch,Mock,MagicMock
from panel_data import atomic_json
from network_environment import normalize,valid_device,panel_access
from device_onboarding import preflight,profile_path,key_for,storage
from device_resources import allocate
from device_test_worker import rules,ports_for
from speaker_registry import speakers
from device_manager import Supervisor,recover

class GenericInstallationTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)/'different project'/'app';self.root.mkdir(parents=True)
  self.network={'interface':'enp8s7','local_ip':'10.42.0.2','subnet':'10.42.0.0/23','router_ip':'10.42.0.1','router_mac':'aa:bb:cc:dd:ee:02'}
  atomic_json(self.root/'linux_network.json',self.network)
  atomic_json(self.root/'voice_device.json',{})
  self.devices=[{'id':'generic-gen1','name':'Arbitrary one','model':'Google Home Mini','ip':'10.42.0.32','port':8009},{'id':'generic-gen2','name':'Arbitrary two','model':'Google Nest Mini','ip':'10.42.1.32','port':8009}]
  self.macs={d['ip']:'aa:bb:cc:dd:ee:'+str(10+i) for i,d in enumerate(self.devices)}
  self.scan();atomic_json(self.root/'device_agent_bindings.json',{d['id']:{'room':'room '+str(i),'ha_device_id':str(i+1)*32,'expected_mac':self.macs[d['ip']]} for i,d in enumerate(self.devices)})
 def scan(self):atomic_json(self.root/'panel_devices.json',{'scanned_at':time.time(),'devices':self.devices})
 def checked(self,index):
  with patch('device_onboarding.socket.create_connection',return_value=MagicMock()),patch('device_onboarding.neighbor',side_effect=lambda ip,**kwargs:self.macs[ip]):return preflight(self.devices[index]['id'],self.root)
 def test_different_subnet_prefix_and_interface_are_shared_by_both_generations(self):
  profiles=[self.checked(i) for i in range(2)]
  self.assertNotEqual(ports_for(profiles[0]),ports_for(profiles[1]))
  for profile in profiles:
   table,text=rules(profile,self.network)
   self.assertIn('enp8s7',text);self.assertIn(profile['ip'],text)
   self.assertNotIn('192.168.50.',text);self.assertNotIn('ens18',text)
   self.assertTrue(table.startswith('mini_device_'))
 def test_new_installation_has_no_fictitious_primary(self):
  rows=speakers(self.root,{})
  self.assertEqual(len(rows),2);self.assertTrue(all(r['speaker_id']!='primary' for r in rows))
  self.assertEqual({r['generation'] for r in rows},{1,2})
 def test_resources_follow_uuid_after_dhcp_change(self):
  profile=self.checked(0);initial=ports_for(profile);self.devices[0]['ip']='10.42.1.99';self.macs['10.42.1.99']=profile['mac'];self.scan()
  new=self.checked(0)
  self.assertEqual(new['key'],profile['key']);self.assertEqual(ports_for(new),initial)
  self.assertEqual(new['network_table'],profile['network_table'])
 def test_rediscovered_uuid_cannot_silently_change_mac(self):
  self.checked(0);self.macs[self.devices[0]['ip']]='aa:bb:cc:dd:ee:ff'
  with self.assertRaises(ValueError):self.checked(0)
 def test_network_and_broadcast_are_derived_from_actual_prefix(self):
  self.assertEqual(valid_device('10.42.0.255',self.network),'10.42.0.255')
  for address in ('10.42.0.0','10.42.1.255','10.43.0.3','10.42.0.2','10.42.0.1','8.8.8.8'):
   with self.assertRaises(ValueError):valid_device(address,self.network)
 def test_panel_access_follows_deployment_not_original_house(self):
  self.assertTrue(panel_access('10.42.1.10','10.42.0.2',self.root))
  self.assertFalse(panel_access('192.168.50.10','10.42.0.2',self.root))
  self.assertFalse(panel_access('10.42.1.10','evil.example',self.root))
  self.assertTrue(panel_access('127.0.0.1','localhost',self.root))
 def test_missing_environment_only_allows_loopback(self):
  (self.root/'linux_network.json').unlink()
  self.assertTrue(panel_access('127.0.0.1','localhost',self.root))
  self.assertFalse(panel_access('10.42.0.3','10.42.0.2',self.root))
 def test_neighbor_lookup_uses_selected_interface(self):
  from network_environment import neighbor
  reply=Mock(stdout=json.dumps([{'dst':'10.42.1.32','dev':'enp8s7','lladdr':'aa:bb:cc:dd:ee:11'}]))
  with patch('network_environment.subprocess.run',return_value=reply) as command:self.assertEqual(neighbor('10.42.1.32',self.network),'aa:bb:cc:dd:ee:11')
  self.assertIn('enp8s7',command.call_args.args[0]);self.assertNotIn('ens18',command.call_args.args[0])
  reply.stdout=json.dumps([{'dst':'10.42.1.32','lladdr':'aa:bb:cc:dd:ee:11'}])
  with patch('network_environment.subprocess.run',return_value=reply):self.assertEqual(neighbor('10.42.1.32',self.network),'aa:bb:cc:dd:ee:11')
 def test_dhcp_relocation_only_restarts_matching_active_identity(self):
  profile=self.checked(0);profile.update(state='queued',desired_mode='agent');atomic_json(profile_path(self.root,profile['key']),profile)
  processes=[]
  def launch(*args,**kwargs):
   p=Mock();p.poll.return_value=None;p.returncode=None;processes.append(p);return p
  supervisor=Supervisor(self.root)
  with patch('device_manager.subprocess.Popen',side_effect=launch),patch('device_manager.neighbor',side_effect=lambda ip,**kwargs:self.macs[ip]):
   supervisor.start(profile['key'],'agent')
   self.devices[0]['ip']='10.42.1.99';self.macs['10.42.1.99']=profile['mac'];self.scan();supervisor.reconcile()
   self.assertEqual(supervisor.workers[profile['key']]['next_ip'],'10.42.1.99')
   processes[0].poll.return_value=0;processes[0].returncode=0;supervisor.tick()
   self.assertEqual(len(processes),2)
   new=json.loads(profile_path(self.root,profile['key']).read_text());self.assertEqual(new['ip'],'10.42.1.99');self.assertEqual(ports_for(new),ports_for(profile))
 def test_recovery_resumes_only_explicitly_enabled_verified_agents(self):
  first,second=[self.checked(i) for i in range(2)]
  for p,mode in ((first,'agent'),(second,None)):
   p.update(state='checked',desired_mode=mode);atomic_json(profile_path(self.root,p['key']),p)
  supervisor=Mock()
  with patch('device_onboarding.transport_verified',return_value=True):recover(supervisor,self.root)
  supervisor.start.assert_called_once_with(first['key'],'agent')
 def test_environment_rejects_live_changes_and_checks_readback(self):
  from deployment_settings import state,save
  data={'configuration':self.network,'expected_revision':state(self.root)['revision'],'keep_legacy':False}
  with patch('deployment_settings.verify_host'):
   result=save(data,self.root)
  self.assertEqual(result['configuration'],self.network)
  atomic_json(self.root.parent/'runtime/device_manager.json',{'running':True,'updated':time.time()})
  self.checked(0);p=json.loads(profile_path(self.root,key_for(self.devices[0]['id'])).read_text());p['state']='active';atomic_json(profile_path(self.root,p['key']),p)
  with patch('deployment_settings.verify_host'):
   with self.assertRaises(ValueError):save({**data,'configuration':{**self.network,'router_ip':'10.42.0.254'},'expected_revision':state(self.root)['revision']},self.root)
 def installer(self):
  path=Path(__file__).resolve().parents[1]/'linux/install_generic.py';spec=importlib.util.spec_from_file_location('install_generic_test',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
 def test_service_generation_uses_selected_user_and_path(self):
  units,rule=self.installer().render('/srv/voice project','alex','/home/alex',False)
  self.assertEqual(set(units),{'mini-panel.service','mini-device-manager.service','mini-update.service','mini-update-recovery.service'})
  text=''.join(units.values())+rule
  self.assertIn('Requires=mini-update-recovery.service',units['mini-panel.service']);self.assertIn(' recover',units['mini-update-recovery.service']);self.assertNotIn('CAP_NET_ADMIN',units['mini-update.service'])
  self.assertIn('User=alex',text);self.assertIn('/srv/voice project',text);self.assertIn('/home/alex',text)
  self.assertNotIn('/home/previous-owner',text);self.assertNotIn('192.168.50.',text)
  with self.assertRaises(ValueError):self.installer().render('/srv/app','invalid;user','/home/user',False)
 def test_prepare_installation_does_not_run_systemctl(self):
  (self.root/'device_manager.py').write_text('# marker')
  user=pwd.getpwuid(__import__('os').getuid()).pw_name
  with patch('subprocess.run') as command:
   units,folder,deployment=self.installer().prepare(self.root.parent,user,self.network,verify_host=False)
  command.assert_not_called();self.assertEqual(deployment['project_directory'],str(self.root.parent));self.assertFalse(deployment['legacy_primary'])
  self.assertTrue((folder/'mini-device-manager.service').exists())

 def test_router_verification_uses_selected_interface_and_checks_identity(self):
  from network_environment import verify_router
  reply=Mock(psrc=self.network['router_ip'],hwsrc=self.network['router_mac'])
  with patch('scapy.all.srp',return_value=([(None,reply)],[])) as request,patch('scapy.all.get_if_hwaddr',return_value='aa:bb:cc:dd:ee:03'):
   verify_router(self.network)
  self.assertEqual(request.call_args.kwargs['iface'],'enp8s7')
  reply.hwsrc='aa:bb:cc:dd:ee:ff'
  with patch('scapy.all.srp',return_value=([(None,reply)],[])),patch('scapy.all.get_if_hwaddr',return_value='aa:bb:cc:dd:ee:03'):
   with self.assertRaises(ValueError):verify_router(self.network)

 def test_generated_units_pass_systemd_parser_with_spaces_in_project_path(self):
  import shutil,subprocess
  analyzer=shutil.which('systemd-analyze')
  if not analyzer:self.skipTest('systemd-analyze not installed')
  folder=self.root.parent;binary=folder/'.venv/bin';binary.mkdir(parents=True)
  real=Path(__file__).resolve().parents[1]/'.venv/bin/python'
  if not real.exists():self.skipTest('Project Linux virtualenv unavailable')
  (binary/'python').symlink_to(real)
  user=pwd.getpwuid(__import__('os').getuid());units,_=self.installer().render(folder,user.pw_name,user.pw_dir,True)
  files=[]
  for name,text in units.items():
   path=folder/name;path.write_text(text);files.append(str(path))
  result=subprocess.run([analyzer,'verify',*files],capture_output=True,text=True)
  self.assertEqual(result.returncode,0,result.stderr)

 def test_ha_client_uses_the_configured_endpoint_in_a_different_house(self):
  from ha_entity_catalog import Client
  home=self.root.parent/'account';(home/'.codex').mkdir(parents=True)
  (home/'.codex/config.toml').write_text('[mcp_servers.home-assistant]\nurl="http://10.42.1.10:8123/api/mcp"\n')
  with patch('ha_entity_catalog.Path.home',return_value=home),patch.object(Client,'rpc',return_value={}):client=Client()
  self.assertEqual(client.url,'http://10.42.1.10:8123/api/mcp')

 def test_codex_executable_is_resolved_for_the_current_service_home(self):
  import codex_backend
  home=self.root.parent/'account';(home/'bin').mkdir(parents=True);program=home/'bin/codex';program.write_text('# synthetic executable')
  with patch('codex_backend.Path.home',return_value=home),patch.object(codex_backend,'ROOT',self.root),patch.dict(codex_backend.os.environ,{'MINI_CODEX_EXE':''}):
   self.assertEqual(codex_backend.executable(),str(program))

 def test_start_can_resolve_identity_after_vm_reboot_with_empty_kernel_cache(self):
  profile=self.checked(0);profile.update(state='queued');atomic_json(profile_path(self.root,profile['key']),profile)
  supervisor=Supervisor(self.root);process=Mock();process.poll.return_value=None
  with patch('device_manager.neighbor',side_effect=ValueError('empty cache')),patch('network_environment.resolve_peer',return_value=profile['mac']) as resolve,patch('device_manager.subprocess.Popen',return_value=process):
   supervisor.start(profile['key'],'agent')
  self.assertEqual(resolve.call_args.args[0]['interface'],'enp8s7')
  self.assertIn(profile['key'],supervisor.workers)
 def test_resume_retries_are_bounded_and_stop_intent_cancels_them(self):
  profile=self.checked(0);profile.update(state='failed',desired_mode='agent');atomic_json(profile_path(self.root,profile['key']),profile)
  supervisor=Supervisor(self.root)
  with patch('device_onboarding.transport_verified',return_value=True),patch.object(supervisor,'start',side_effect=ValueError('offline')) as start:
   supervisor.resume_requested();supervisor.resume_requested()
   self.assertEqual(start.call_count,1)
   current=json.loads(profile_path(self.root,profile['key']).read_text());current['desired_mode']=None;atomic_json(profile_path(self.root,profile['key']),current)
   supervisor.retry_after[profile['key']]=(0,0);supervisor.resume_requested();self.assertEqual(start.call_count,1)

 def test_disconnect_intent_wins_even_before_stop_job_is_processed(self):
  profile=self.checked(0);profile.update(state='queued',desired_mode='agent');atomic_json(profile_path(self.root,profile['key']),profile)
  supervisor=Supervisor(self.root);process=Mock();process.poll.return_value=None;process.returncode=None
  with patch('device_manager.subprocess.Popen',return_value=process) as launch,patch('device_manager.neighbor',return_value=profile['mac']):
   supervisor.start(profile['key'],'agent');supervisor.restart(profile['key'])
   latest=json.loads(profile_path(self.root,profile['key']).read_text());latest['desired_mode']=None;atomic_json(profile_path(self.root,profile['key']),latest)
   process.poll.return_value=0;process.returncode=0;supervisor.tick()
   self.assertEqual(launch.call_count,1);self.assertEqual(supervisor.workers,{})

 def test_legacy_disconnect_intent_also_survives_service_restart(self):
  from network_environment import legacy_enabled
  from speaker_registry import control
  from unittest.mock import patch
  atomic_json(self.root/'linux_network.json',{**self.network,'mini_ip':'10.42.0.50','mini_mac':'aa:bb:cc:dd:ee:50'})
  atomic_json(self.root/'voice_device.json',{'name':'Imported speaker','ip_address':'10.42.0.50','room':'Imported room'})
  with patch('speaker_registry.manager_ready',return_value=True):
   control('primary','disconnect',self.root)
   self.assertFalse(legacy_enabled(self.root))
   control('primary','connect',self.root)
   self.assertTrue(legacy_enabled(self.root))
