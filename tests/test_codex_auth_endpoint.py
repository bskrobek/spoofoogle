import json
from unittest.mock import Mock,patch
import test_api_panel_endpoint as baseline

class CodexAuthEndpointTests(baseline.AIEndpointTests):
 def test_codex_auth_requires_login_and_csrf_header(self):
  self.assertEqual(self.request('GET','/api/codex/auth')[0],401)
  self.assertEqual(self.request('POST','/api/codex/auth',{'action':'start'},{'X-Mini-Panel':'1'})[0],401)
  headers=self.login();headers.pop('X-Mini-Panel')
  self.assertEqual(self.request('POST','/api/codex/auth',{'action':'start'},headers)[0],403)
 def test_start_cancel_status_are_strict_and_do_not_accept_commands(self):
  headers=self.login();item=Mock();item.status.return_value={'installed':True,'authenticated':False,'job':None}
  item.start.return_value={'installed':True,'job':{'id':'synthetic','state':'waiting','verification_uri':'https://auth.openai.com/codex/device','user_code':'ABCD-EFGHJ'}}
  item.cancel.return_value={'installed':True,'job':{'id':'synthetic','state':'cancelled'}}
  with patch('codex_auth.manager',return_value=item) as manager:
   self.assertEqual(self.request('POST','/api/codex/auth',{'action':'start','command':'unexpected'},headers)[0],400)
   self.assertEqual(self.request('POST','/api/codex/auth',{'action':'logout'},headers)[0],400)
   self.assertEqual(self.request('POST','/api/codex/auth',{'action':'cancel'},headers)[0],400)
   status,_,body=self.request('POST','/api/codex/auth',{'action':'start'},headers)
   self.assertEqual(status,200);self.assertEqual(body['codex_auth']['job']['user_code'],'ABCD-EFGHJ')
   self.assertEqual(self.request('POST','/api/codex/auth',{'action':'cancel','job_id':'synthetic'},headers)[0],200)
   item.cancel.assert_called_once_with('synthetic')
   self.assertEqual(self.request('GET','/api/codex/auth',headers=headers)[0],200)
   item.start.assert_called_once()
