import http.client,json,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from panel_server import PanelServer,password_record
from ai_backend_settings import public_state

class AIEndpointTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  auth=self.root.parent/'auth.json';auth.write_text(json.dumps(password_record('synthetic-password')))
  self.allowed=patch('panel_server.Handler.allowed',return_value=True);self.allowed.start();self.addCleanup(self.allowed.stop)
  self.server=PanelServer(('127.0.0.1',0),self.root,auth)
  self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.addCleanup(self.stop)
 def stop(self):self.server.shutdown();self.server.server_close();self.thread.join(timeout=3)
 def request(self,method,path,data=None,headers=None):
  c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
  c.request(method,path,body=json.dumps(data) if data is not None else None,headers=headers or {})
  r=c.getresponse();status=r.status;h=dict(r.getheaders());body=json.loads(r.read());c.close();return status,h,body
 def login(self):
  status,h,_=self.request('POST','/api/login',{'password':'synthetic-password'},{'X-Mini-Panel':'1'})
  self.assertEqual(status,200);return {'Cookie':h['Set-Cookie'].split(';')[0],'X-Mini-Panel':'1'}
 def test_both_ai_endpoints_require_login_and_csrf_header(self):
  self.assertEqual(self.request('GET','/api/ai')[0],401)
  self.assertEqual(self.request('POST','/api/ai',{}, {'X-Mini-Panel':'1'})[0],401)
  self.assertEqual(self.request('POST','/api/ai/check',{}, {'X-Mini-Panel':'1'})[0],401)
  headers=self.login();headers.pop('X-Mini-Panel')
  self.assertEqual(self.request('POST','/api/ai',{},headers)[0],403)
 def test_credential_save_and_get_return_status_without_secret(self):
  headers=self.login();revision=public_state(self.root)['revision'];key='sk-synthetic-no-cloud-1234567890'
  status,_,body=self.request('POST','/api/ai',{'expected_revision':revision,'backend':'codex','api_key':key,'model':'gpt-6.2-sol','web_search':False},headers)
  self.assertEqual(status,200);self.assertTrue(body['ai_backend']['api_key_configured']);self.assertNotIn(key,json.dumps(body))
  status,_,body=self.request('GET','/api/ai',headers=headers)
  self.assertEqual(status,200);self.assertNotIn(key,json.dumps(body))
 def test_shared_mcp_endpoints_require_login_and_csrf(self):
  self.assertEqual(self.request('POST','/api/mcp',{}, {'X-Mini-Panel':'1'})[0],401)
  self.assertEqual(self.request('POST','/api/mcp/check',{}, {'X-Mini-Panel':'1'})[0],401)
  headers=self.login();headers.pop('X-Mini-Panel')
  self.assertEqual(self.request('POST','/api/mcp',{},headers)[0],403)
 def test_shared_mcp_check_cannot_receive_an_actuator_payload(self):
  headers=self.login()
  self.assertEqual(self.request('POST','/api/mcp/check',{'action':'turn_on'},headers)[0],400)
  with patch('mcp_settings.check',return_value={'ok':True,'message':'synthetic'}) as check:
   self.assertEqual(self.request('POST','/api/mcp/check',{},headers)[0],200)
   check.assert_called_once_with(self.root)
 def test_check_is_read_only_and_rejects_payload(self):
  headers=self.login()
  self.assertEqual(self.request('POST','/api/ai/check',{'question':'unexpected'},headers)[0],400)
  with patch('ai_backend_settings.check',return_value={'backend':'codex','api_key_configured':False}) as check:
   self.assertEqual(self.request('POST','/api/ai/check',{},headers)[0],200)
   check.assert_called_once_with(self.root)

if __name__=='__main__':unittest.main()
