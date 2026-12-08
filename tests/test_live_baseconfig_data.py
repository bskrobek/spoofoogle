import json
from pathlib import Path
import tempfile
import unittest
from live_baseconfig_data import save,load,BODY,META
from bootstrap_replay import BootstrapReplay


class DeviceConfigTests(unittest.TestCase):
    def test_exact_binary_replay_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            body=b'\x0a\x03abc'
            save(root,body,{'content-type':'application/octet-stream'})
            from bootstrap_fixtures import empty_routes
            replay=BootstrapReplay(empty_routes(root),device_baseconfig_directory=root)
            response=replay.match_response('clients3.google.com','/cast/chromecast/device/baseconfig?private=unused',b'')
            self.assertEqual(response.body,body)
            self.assertEqual(response.route_id,'owned_device_baseconfig')
            self.assertEqual(dict(response.headers)['content-type'],'application/octet-stream')
            self.assertNotIn('abc',(root/META).read_text())
            (root/BODY).write_bytes(b'corrupted')
            with self.assertRaises(ValueError):
                load(root)

    def test_default_capture_does_not_persist_baseconfig_and_opt_in_does(self):
        from unittest.mock import patch
        from test_registration_capture_bridge import BridgeTests,FakeResponse
        import io
        import registration_capture_server as server
        setup=BridgeTests()
        setup.setUp()
        self.addCleanup(setup.doCleanups)
        class ConfigResponse(FakeResponse):
            headers={'Content-Type':'application/octet-stream'}
            def __init__(self): self.data=io.BytesIO(b'\x0a\x03abc')
        class Opener:
            def open(self,request,timeout): return ConfigResponse()
        value={'method':'GET','path':server.BASECONFIG_PATH,'headers':[],'body':''}
        with patch.object(server.urllib.request,'build_opener',return_value=Opener()):
            server.Capture(setup.root,10,20,clock=lambda:1000).capture(value)
            self.assertFalse((setup.root/META).exists())
            capture=server.Capture(setup.root,10,20,clock=lambda:1000,save_baseconfig=True)
            capture.capture(value)
            self.assertTrue(capture.report()['baseconfig_saved'])
            self.assertEqual(load(setup.root).body,b'\x0a\x03abc')
