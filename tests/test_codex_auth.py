"""Synthetic device login process; never authenticates an OpenAI account."""
import json,os,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import codex_auth

class ChallengeTests(unittest.TestCase):
 def test_official_link_and_ansi_code_are_parsed(self):
  parsed=codex_auth.parse_challenge('Open https://auth.openai.com/codex/device\nCode: \x1b[32mABCD-EFGHJ\x1b[0m\n')
  self.assertEqual(parsed,('https://auth.openai.com/codex/device','ABCD-EFGHJ'))
 def test_untrusted_login_links_are_rejected(self):
  for url in ('https://evil.invalid/device','https://auth.openai.com.evil.invalid/device','http://auth.openai.com/device','https://auth.openai.com:444/device','https://user:pass@auth.openai.com/device'):
   self.assertIsNone(codex_auth.parse_challenge(url+'\nABCD-EFGHJ'))

@unittest.skipUnless(os.name=='posix','Synthetic executable integration uses a POSIX shebang')
class LoginProcessTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  base=Path(self.tmp.name);self.root=base/'project/app';self.root.mkdir(parents=True)
  self.home=base/'codex-home';self.home.mkdir()
  self.old=b'{"auth_mode":"chatgpt","tokens":{"access_token":"old-access","refresh_token":"old-refresh"}}'
  (self.home/'auth.json').write_bytes(self.old)
  (self.home/'config.toml').write_text('model = "synthetic-model"\n[mcp_servers.synthetic]\nurl = "http://127.0.0.1/mcp"\n')
  (self.root/'assistant_backend.json').write_text('{"backend":"codex"}')
  self.executable=base/'fake-codex'
  self.patches=[patch('codex_auth.auth_home',return_value=self.home),patch('codex_backend.executable',return_value=str(self.executable)),patch('codex_auth.subprocess.run',return_value=NS(returncode=0,stdout='Logged in using ChatGPT'))]
  for item in self.patches:item.start();self.addCleanup(item.stop)
  self.manager=codex_auth.Manager(self.root);self.addCleanup(self.manager.close)
 def script(self,mode):
  self.executable.write_text('''#!/usr/bin/env python3
import json,os,time
from pathlib import Path
print('https://auth.openai.com/codex/device',flush=True)
print('ABCD-EFGHJ',flush=True)
print('sk-synthetic-private-process-output',flush=True)
mode='''+repr(mode)+'''
if mode=='wait':time.sleep(30)
if mode in ('success','api'):
 data={'auth_mode':'chatgpt' if mode=='success' else 'api_key','tokens':{'access_token':'new-access','refresh_token':'new-refresh'},'forbidden_env_present':bool(os.environ.get('OPENAI_API_KEY') or os.environ.get('CODEX_ACCESS_TOKEN'))}
 (Path(os.environ['CODEX_HOME'])/'auth.json').write_text(json.dumps(data))
''')
  self.executable.chmod(0o700)
 def wait(self,states):
  deadline=time.monotonic()+6
  while time.monotonic()<deadline:
   result=self.manager.status()
   if result['job']['state'] in states:return result
   time.sleep(.02)
  self.fail('Login did not reach expected state: '+str(self.manager.status()))
 def test_start_exposes_only_challenge_and_is_idempotent(self):
  self.script('wait');first=self.manager.start();status=self.wait({'waiting'})
  second=self.manager.start();self.assertEqual(first['job']['id'],second['job']['id'])
  self.assertEqual(status['job']['user_code'],'ABCD-EFGHJ')
  self.assertNotIn('sk-synthetic-private-process-output',json.dumps(status))
  self.assertNotIn('old-access',json.dumps(status));self.assertEqual((self.home/'auth.json').read_bytes(),self.old)
 def test_cancel_keeps_existing_auth_and_removes_private_workspace(self):
  self.script('wait');self.manager.start();status=self.wait({'waiting'})
  self.manager.cancel(status['job']['id']);self.manager.close()
  self.assertEqual((self.home/'auth.json').read_bytes(),self.old)
  self.assertEqual(list(self.home.glob('spoofoogle-login-*')),[])
  self.assertNotIn('user_code',self.manager.status()['job'])
 def test_success_commits_chatgpt_only_and_keeps_mcp_configuration(self):
  self.script('success')
  with patch.dict(os.environ,{'OPENAI_API_KEY':'sk-environment-secret','CODEX_ACCESS_TOKEN':'environment-token'}):
   self.manager.start();self.wait({'completed','failed'})
  self.assertEqual(self.manager.status()['job']['state'],'completed')
  current=json.loads((self.home/'auth.json').read_text())
  self.assertEqual(current['tokens']['access_token'],'new-access');self.assertFalse(current['forbidden_env_present'])
  self.assertEqual((self.home/'auth.json').stat().st_mode&0o777,0o600)
  self.assertIn('[mcp_servers.synthetic]',(self.home/'config.toml').read_text())
  self.assertTrue(codex_auth.generation(self.root))
  self.assertNotIn('new-access',json.dumps(self.manager.status()))
 def test_api_login_or_missing_auth_file_is_not_accepted(self):
  for mode in ('api','missing'):
   self.script(mode);self.manager=codex_auth.Manager(self.root);self.addCleanup(self.manager.close)
   self.manager.start();self.assertEqual(self.wait({'failed','completed'})['job']['state'],'failed')
   self.assertEqual((self.home/'auth.json').read_bytes(),self.old)
 def test_expired_login_does_not_replace_auth(self):
  self.script('wait')
  with patch.object(codex_auth,'LIFETIME',.1):self.manager.start()
  self.assertEqual(self.wait({'expired','failed'})['job']['state'],'expired')
  self.assertEqual((self.home/'auth.json').read_bytes(),self.old)
 def test_stale_cancel_does_not_stop_current_login(self):
  self.script('wait');self.manager.start();self.wait({'waiting'})
  with self.assertRaises(ValueError):self.manager.cancel('stale-id')
  self.assertEqual(self.manager.status()['job']['state'],'waiting')

class GenerationTests(unittest.TestCase):
 def test_new_login_generation_replaces_cached_cli_session(self):
  import codex_session
  old=Mock();old.process.poll.return_value=None;new=Mock();new.process.poll.return_value=None
  with patch.object(codex_session,'_session',old),patch.object(codex_session,'_login_generation','before'),patch('codex_auth.generation',return_value='after'),patch.object(codex_session,'Session',return_value=new) as factory:
   self.assertIs(codex_session.get_session(),new);old.close.assert_called_once();factory.assert_called_once()
   self.assertIs(codex_session.get_session(),new);self.assertEqual(factory.call_count,1)

class CleanProfileTests(unittest.TestCase):
 def test_missing_home_mcp_is_not_created_by_cli_override(self):
  from codex_backend import home_mcp_args
  with tempfile.TemporaryDirectory() as directory:
   path=Path(directory)/'config.toml';self.assertEqual(home_mcp_args(path),[])
   path.write_text('cli_auth_credentials_store="file"\n')
   self.assertEqual(home_mcp_args(path),[])
 def test_existing_mcp_override_is_preserved_and_disabled_server_respected(self):
  from codex_backend import home_mcp_args
  with tempfile.TemporaryDirectory() as directory:
   path=Path(directory)/'config.toml'
   path.write_text('[mcp_servers.home-assistant]\nurl="http://127.0.0.1/mcp"\n')
   self.assertIn('mcp_servers.home-assistant.tool_timeout_sec=12',home_mcp_args(path))
   path.write_text('[mcp_servers.home-assistant]\nurl="http://127.0.0.1/mcp"\nenabled=false\n')
   self.assertEqual(home_mcp_args(path),[])

if __name__=='__main__':unittest.main()
