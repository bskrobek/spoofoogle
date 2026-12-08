import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
import device_onboarding as d
from device_test_worker import rules,validate_profile
class DeviceOnboardingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  self.network={'interface':'ens18','local_ip':'192.168.50.56','mini_ip':'192.168.50.53','mini_mac':'02:00:00:00:00:10','router_ip':'192.168.50.1','router_mac':'02:00:00:00:00:01'}
  (self.root/'linux_network.json').write_text(json.dumps(self.network))
  self.device={'id':'synthetic-office','ip':'192.168.50.32','name':'Office','model':'Google Nest Mini','port':8009}
  self.scan()
 def scan(self):
  (self.root/'panel_devices.json').write_text(json.dumps({'scanned_at':time.time(),'devices':[self.device]}))
 def checked(self):
  with patch.object(d.socket,'create_connection',return_value=MagicMock()),patch.object(d,'neighbor',return_value='aa:bb:cc:dd:ee:10'):
   return d.preflight(self.device['id'],self.root)
 def ready(self):
  path=self.root.parent/'runtime/device_manager.json';path.parent.mkdir(exist_ok=True)
  path.write_text(json.dumps({'running':True,'updated':time.time()}))
 def test_preflight_has_no_privileged_side_effect(self):
  with patch.object(d.socket,'create_connection',return_value=MagicMock()),patch.object(d,'neighbor',return_value='aa:bb:cc:dd:ee:10'),patch.object(d.subprocess,'run') as command:
   profile=d.preflight(self.device['id'],self.root)
  command.assert_not_called();self.assertEqual(profile['state'],'checked')
  self.assertFalse(profile['transport_verified'])
 def test_main_mini_and_router_cannot_be_selected(self):
  for ip in ['192.168.50.53','192.168.50.56','192.168.50.1','8.8.8.8','127.0.0.1','192.168.50.255']:
   self.device['ip']=ip;self.scan()
   with self.assertRaises(ValueError):d.target(self.device['id'],self.root)
 def test_stale_scan_rejected(self):
  with self.assertRaises(ValueError):d.target(self.device['id'],self.root,now=time.time()+301)
 def test_only_discovered_id_is_accepted(self):
  with self.assertRaises(ValueError):d.preflight('192.168.50.32',self.root)
 def test_request_requires_manager_and_fresh_preflight(self):
  self.checked()
  with self.assertRaises(ValueError):d.request('start_test',self.device['id'],self.root)
  self.ready();result=d.request('start_test',self.device['id'],self.root)
  self.assertEqual(result['state'],'queued')
  jobs=list(d.storage(self.root,'device_requests').glob('*.json'));self.assertEqual(len(jobs),1)
  self.assertEqual(set(json.loads(jobs[0].read_text())),{'action','key','requested'})
  with self.assertRaises(ValueError):d.request('start_test',self.device['id'],self.root)
 def test_full_agent_requires_ha_binding_and_successful_transport_test(self):
  profile=self.checked();self.ready()
  with self.assertRaises(ValueError):d.request('start_agent',self.device['id'],self.root)
  binding={'room':'gabinet','expected_mac':profile['mac'],'ha_device_id':'b'*32}
  (self.root/'device_agent_bindings.json').write_text(json.dumps({self.device['id']:binding}))
  with self.assertRaises(ValueError):d.request('start_agent',self.device['id'],self.root)
  report=d.storage(self.root,'device_tests')/(profile['key']+'.json')
  report.write_text(json.dumps({'s3_tls_accepted':1,'response_submitted':1}))
  self.assertEqual(d.request('start_agent',self.device['id'],self.root)['state'],'queued')
  jobs=list(d.storage(self.root,'device_requests').glob('*.json'))
  self.assertEqual(json.loads(jobs[0].read_text())['action'],'start_agent')
 def test_known_device_can_be_rechecked_when_mdns_disappears(self):
  saved=self.checked();(self.root/'panel_devices.json').unlink()
  with patch.object(d.socket,'create_connection',return_value=MagicMock()),patch.object(d,'neighbor',return_value=saved['mac']):
   checked=d.preflight(self.device['id'],self.root)
  self.assertEqual(checked['mac'],saved['mac'])
  self.assertEqual(checked['ip'],'192.168.50.32')
  self.ready();self.assertEqual(d.request('start_test',self.device['id'],self.root)['state'],'queued')
 def test_successful_transport_evidence_survives_an_empty_latest_report(self):
  profile=self.checked()
  evidence=d.storage(self.root,'device_evidence')/(profile['key']+'.json')
  evidence.write_text(json.dumps({'id':profile['id'],'mac':profile['mac'],'s3_tls_accepted':1,'response_submitted':1}))
  self.assertTrue(d.transport_verified(profile,self.root))
  self.assertFalse(d.transport_verified({**profile,'mac':'aa:bb:cc:dd:ee:12'},self.root))
 def test_stop_does_not_require_new_discovery(self):
  self.checked();self.ready();(self.root/'panel_devices.json').unlink()
  self.assertEqual(d.request('stop_test',self.device['id'],self.root)['state'],'stopping')
 def test_arbitrary_commands_and_paths_rejected(self):
  self.checked();self.ready()
  with self.assertRaises(ValueError):d.request('shell',self.device['id'],self.root)
  with self.assertRaises(ValueError):d.profile_path(self.root,'../../test')
 def test_network_rules_exclude_gen1_and_target_only_office(self):
  profile={**self.device,'mac':'aa:bb:cc:dd:ee:10'}
  table,text=rules(profile,self.network)
  self.assertEqual(table,'mini_test_32');self.assertIn('ip saddr 192.168.50.32',text)
  self.assertNotIn('192.168.50.53',text);self.assertNotIn('mini_asystent',text)
  self.assertIn('ip daddr 192.168.50.56 tcp dport 443',text);self.assertIn('redirect to :9432',text)
  self.assertIn('ip daddr 192.168.50.56 tcp dport 80 counter redirect to :10432',text)
  self.assertNotIn('redirect to :80\n',text)
 def test_worker_rejects_identity_conflicts(self):
  for mac in [self.network['mini_mac'],self.network['router_mac'],'ff:ff:ff:ff:ff:ff','bad']:
   with self.assertRaises(ValueError):validate_profile({**self.device,'mac':mac},self.network)
if __name__=='__main__':unittest.main()
