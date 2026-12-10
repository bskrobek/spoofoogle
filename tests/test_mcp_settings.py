import json,tempfile,tomllib,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import mcp_settings as mcp
from ai_backend_settings import public_state,secret,config

class MCPSettingsTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.home=Path(self.tmp.name);self.root=self.home/'app';self.root.mkdir()
  self.homepatch=patch('mcp_settings.Path.home',return_value=self.home);self.homepatch.start();self.addCleanup(self.homepatch.stop)
  self.path=self.home/'.codex/config.toml'
 def save(self,url='http://127.0.0.1:9583',token='synthetic-mcp-secret'):
  return mcp.save(self.root,{'expected_revision':public_state(self.root)['revision'],'url':url,'token':token})
 def test_cli_and_local_client_use_same_saved_connection_without_changing_backend(self):
  state=self.save();server=tomllib.loads(self.path.read_text())['mcp_servers']['home-assistant']
  self.assertEqual(config(self.root)['backend'],'codex');self.assertTrue(state['mcp_configured'])
  self.assertEqual(server['url'],secret(self.root)['mcp_url'])
  self.assertEqual(server['http_headers']['Authorization'],'Bearer synthetic-mcp-secret')
  self.assertNotIn('synthetic-mcp-secret',json.dumps(state))
  self.assertEqual(self.path.stat().st_mode&0o777,0o600)
 def test_other_codex_preferences_and_servers_are_preserved(self):
  self.path.parent.mkdir();self.path.write_text('model="synthetic-model"\n[mcp_servers.other]\ncommand="other-tool"\n[mcp_servers.home-assistant]\nurl="http://127.0.0.1:9583"\n[mcp_servers.home-assistant.tools.test]\nenabled=false\n[projects."/example"]\ntrust_level="untrusted"\n')
  self.save();value=tomllib.loads(self.path.read_text())
  self.assertEqual(value['model'],'synthetic-model')
  self.assertEqual(value['mcp_servers']['other']['command'],'other-tool')
  self.assertFalse(value['mcp_servers']['home-assistant']['tools']['test']['enabled'])
  self.assertEqual(value['projects']['/example']['trust_level'],'untrusted')
 def test_same_url_retains_token_but_new_url_does_not_send_old_credentials(self):
  self.save();self.save(token='');self.assertEqual(secret(self.root)['mcp_token'],'synthetic-mcp-secret')
  self.save(url='http://127.0.0.1:9584',token='')
  self.assertEqual(secret(self.root)['mcp_token'],'')
  self.assertNotIn('http_headers',tomllib.loads(self.path.read_text())['mcp_servers']['home-assistant'])
 def test_stale_revision_and_credential_bearing_urls_do_not_write(self):
  for data in ({'expected_revision':'old','url':'http://127.0.0.1:9583'}, {'expected_revision':public_state(self.root)['revision'],'url':'http://user:password@localhost'}):
   with self.assertRaises(ValueError):mcp.save(self.root,data)
  self.assertFalse(self.path.exists())
 def test_failed_shared_secret_write_rolls_back_codex_configuration(self):
  self.save();before=self.path.read_bytes()
  with patch.object(mcp,'_write',side_effect=OSError):
   with self.assertRaises(OSError):self.save(url='http://127.0.0.1:9584')
  self.assertEqual(self.path.read_bytes(),before)
 def test_existing_auth_can_supply_token_when_importing_same_cli_connection(self):
  self.path.parent.mkdir();self.path.write_text('[mcp_servers.home-assistant]\nurl="http://127.0.0.1:9583"\nhttp_headers={Authorization="Bearer existing-synthetic-token"}\n')
  self.save(token='');self.assertEqual(secret(self.root)['mcp_token'],'existing-synthetic-token')
 def test_check_verifies_registry_access_without_actuator_commands(self):
  self.save();client=Mock()
  def rpc(method,args):
   if method=='tools/list':return {'tools':[{'name':name} for name in mcp.REQUIRED_TOOLS]}
   return {'structuredContent':{'success':True,'result':[]}}
  client.rpc.side_effect=rpc
  with patch('ha_entity_catalog.Client',return_value=client):result=mcp.check(self.root)
  self.assertTrue(result['ok'])
  ws=[c.args[1]['arguments']['ws_command'] for c in client.rpc.call_args_list if c.args[0]=='tools/call' and c.args[1]['name']=='ha_call_service']
  self.assertEqual(ws,['config/area_registry/list'])
 def test_check_does_not_expose_exception_details(self):
  self.save()
  with patch('ha_entity_catalog.Client',side_effect=RuntimeError('synthetic-mcp-secret')):result=mcp.check(self.root)
  self.assertFalse(result['ok']);self.assertNotIn('synthetic-mcp-secret',json.dumps(result))

 def test_saved_status_survives_reload_and_is_invalidated_by_connection_change(self):
  self.save()
  with patch.object(mcp,'_check',return_value={'ok':True,'message':'OK'}):mcp.check(self.root)
  status=public_state(self.root)['mcp_connection_check']
  self.assertTrue(status['ok']);self.assertGreater(status['checked_at'],0)
  self.assertNotIn('fingerprint',status)
  self.save(url='http://127.0.0.1:9584')
  self.assertEqual(public_state(self.root)['mcp_connection_check'],{})
 def test_failed_recheck_removes_connected_status(self):
  self.save()
  for ok in (True,False):
   with patch.object(mcp,'_check',return_value={'ok':ok,'message':'test'}):mcp.check(self.root)
   self.assertEqual(public_state(self.root)['mcp_connection_check']['ok'],ok)

 def test_local_first_defaults_off_until_mcp_is_verified(self):
  from speaker_settings import settings
  self.save()
  self.assertFalse(settings(self.root,'all')['local_first'])
  with patch.object(mcp,'_check',return_value={'ok':False,'message':'test'}):mcp.check(self.root)
  self.assertFalse(settings(self.root,'all')['local_first'])
  with patch.object(mcp,'_check',return_value={'ok':True,'message':'test'}):mcp.check(self.root)
  self.assertTrue(settings(self.root,'all')['local_first'])
 def test_successful_mcp_check_preserves_explicit_local_first_opt_out(self):
  from speaker_settings import save,settings
  self.save();save(self.root,'all',{'local_first':False})
  with patch.object(mcp,'_check',return_value={'ok':True,'message':'test'}):mcp.check(self.root)
  self.assertFalse(settings(self.root,'all')['local_first'])

 def test_empty_url_keeps_saved_connection_without_rewriting_secrets(self):
  before=self.save();raw=self.path.read_bytes();saved=secret(self.root)
  after=self.save(url='',token='')
  self.assertEqual(after['revision'],before['revision']);self.assertEqual(self.path.read_bytes(),raw);self.assertEqual(secret(self.root),saved)
 def test_empty_url_can_update_token_for_the_saved_server(self):
  self.save();self.save(url='',token='synthetic-replacement-token')
  self.assertEqual(secret(self.root)['mcp_url'],'http://127.0.0.1:9583');self.assertEqual(secret(self.root)['mcp_token'],'synthetic-replacement-token')
 def test_empty_url_without_existing_connection_is_rejected(self):
  with self.assertRaises(ValueError):self.save(url='',token='')
  self.assertFalse(self.path.exists())
