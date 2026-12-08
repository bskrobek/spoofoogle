import base64
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from test_registration_capture_bridge import BridgeTests,FakeResponse
import registration_capture_server as server
from registration_capture_client import OAUTH_PATH,RegistrationCapture
from owned_oauth_data import save,load


class OAuthTests(unittest.TestCase):
    def setUp(self):
        self.setup=BridgeTests()
        self.setup.setUp()
        self.addCleanup(self.setup.doCleanups)
        self.root=self.setup.root
        self.setup.state.update(block_wan=True,capture_registration=False,bootstrap_window_active=False)
        self.setup.write()

    def test_scoped_fetch_keeps_mini_wan_blocked_and_caches_exact_reply(self):
        class OAuthResponse(FakeResponse):
            headers={'Content-Type':'application/x-protobuf'}
            def __init__(self): self.data=io.BytesIO(b'\x0a\x03abc')
        class Opener:
            def open(self,request,timeout):
                self.url=request.full_url
                return OAuthResponse()
        capture=server.Capture(self.root,10,20,clock=lambda:1000,oauth_only=True)
        value={'method':'POST','path':OAUTH_PATH,'headers':[['content-type','application/x-protobuf']],
               'body':base64.b64encode(b'\x0a\x03req').decode()}
        opener=Opener()
        with patch.object(server.urllib.request,'build_opener',return_value=opener):
            self.assertEqual(capture.capture(value).body,b'\x0a\x03abc')
        self.assertEqual(opener.url,'https://clients3.google.com'+OAUTH_PATH)
        self.assertEqual(load(self.root).body,b'\x0a\x03abc')
        self.assertTrue(json.loads((self.root/'wan_stats.json').read_text())['block_wan'])
        self.assertGreater(capture.remaining(),0)
        capture.oauth_deadline=0
        self.assertEqual(capture.remaining(),0)

    def test_oauth_mode_rejects_other_endpoints_and_unblocked_mini(self):
        value={'method':'POST','path':server.PATH,'headers':[],'body':base64.b64encode(b'x').decode()}
        with self.assertRaises(ValueError): server.request_data(value,oauth_only=True)
        capture=server.Capture(self.root,10,20,clock=lambda:1000,oauth_only=True)
        self.setup.state['block_wan']=False
        self.setup.write()
        with patch.object(server.urllib.request,'build_opener',side_effect=AssertionError('no network')):
            with self.assertRaises(PermissionError): capture.capture(value)

    def test_oauth_never_returns_registration_reply(self):
        from registration_capture_data import save_response
        from test_registration_capture_bridge import REPLY
        save_response(self.root,REPLY,{'content-type':'application/protobuf'})
        save(self.root,b'\x0a\x03abc',{'content-type':'application/x-protobuf'})
        with patch('http.client.HTTPConnection',side_effect=AssertionError('local fixture only')):
            response=RegistrationCapture(self.root).reply('clients3.google.com','POST',OAUTH_PATH,
                'application/x-protobuf',b'body',[])
        self.assertEqual(response.body,b'\x0a\x03abc')
