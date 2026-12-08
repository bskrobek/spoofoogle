import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from setup_public_config import ensure,ready

class PublicSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'app';self.root.mkdir()
    def body(self):return b")]}'\n"+json.dumps({'applications':[{'app_id':'public-test'}],'enabled_app_ids':['public-test'],'remote_control_app_config':{'enabled':True}}).encode()
    def opener(self,body):
        response=Mock();response.status=200;response.read1.side_effect=[body,b''];response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        opener=Mock();opener.open.return_value=response;return opener
    def test_no_download_without_explicit_permission(self):
        with patch('setup_public_config.urllib.request.build_opener') as build:
            self.assertFalse(ensure(self.root,False)['ready']);build.assert_not_called()
    def test_one_fixed_public_download_then_local_reuse(self):
        opener=self.opener(self.body())
        with patch('setup_public_config.urllib.request.build_opener',return_value=opener):
            self.assertTrue(ensure(self.root,True)['downloaded'])
            self.assertFalse(ensure(self.root,True)['downloaded'])
        request=opener.open.call_args.args[0]
        self.assertEqual(request.full_url,'https://clients3.google.com/cast/chromecast/device/baseconfig')
        self.assertFalse(request.has_header('Authorization'));self.assertTrue(ready(self.root))
        opener.open.assert_called_once()
    def test_invalid_response_is_not_installed(self):
        with patch('setup_public_config.urllib.request.build_opener',return_value=self.opener(b'not-json')):
            with self.assertRaises(ValueError):ensure(self.root,True)
        self.assertFalse((self.root/'public_baseconfig.body.bin').exists())
