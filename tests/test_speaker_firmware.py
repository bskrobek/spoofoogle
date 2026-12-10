import json,time,unittest
from unittest.mock import Mock,patch
import speaker_firmware as firmware

class FirmwareTests(unittest.TestCase):
 def response(self,value):
  response=Mock();response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False);response.read.return_value=json.dumps(value).encode();return response
 def test_only_firmware_fields_are_kept_and_api_version_is_ignored(self):
  opener=Mock();opener.open.return_value=self.response({'build_version':'123456','cast_build_revision':'3.78.synthetic','version':13,'ssid':'private-network','mac_address':'private-value'})
  with patch.object(firmware.urllib.request,'build_opener',return_value=opener):result=firmware.read('10.42.0.32')
  self.assertEqual(result['cast_version'],'3.78.synthetic');self.assertEqual(result['build_number'],'123456');self.assertEqual(result['status'],'ok')
  self.assertNotIn('private',json.dumps(result));self.assertNotIn('version',result)
  self.assertEqual(opener.open.call_args.kwargs['timeout'],1)
 def test_https_is_a_fallback_when_http_fails(self):
  opener=Mock();opener.open.side_effect=[OSError(),self.response({'build_version':123456,'cast_build_revision':'1.68.cast_synthetic'})]
  with patch.object(firmware.urllib.request,'build_opener',return_value=opener):result=firmware.read('10.42.0.32')
  self.assertEqual(result['build_number'],'123456');self.assertEqual(len(opener.open.call_args_list),2)
  self.assertTrue(opener.open.call_args_list[1].args[0].full_url.startswith('https://10.42.0.32:8443/'))
 def test_unavailable_endpoint_does_not_invent_a_version(self):
  opener=Mock();opener.open.side_effect=OSError()
  with patch.object(firmware.urllib.request,'build_opener',return_value=opener):result=firmware.read('10.42.0.32')
  self.assertEqual(result['status'],'unavailable');self.assertIsNone(result['cast_version']);self.assertIsNone(result['build_number'])
 def test_non_lan_destinations_and_redirects_are_rejected(self):
  for ip in ('8.8.8.8','127.0.0.1','169.254.1.1','host.example'):
   with self.assertRaises(ValueError):firmware.read(ip)
  with self.assertRaises(ValueError):firmware.NoRedirect().redirect_request(None,None,None,None,None,None)
 def test_malformed_and_oversized_values_do_not_reach_panel_state(self):
  result=firmware.public_metadata({'cast_version':'<script>','build_number':'x'*121,'checked_at':float('inf'),'token':'secret'})
  self.assertEqual(result,{'cast_version':None,'build_number':None,'checked_at':None,'status':'unavailable'})
  opener=Mock();response=self.response({});response.read.return_value=b'x'*65537;opener.open.return_value=response
  with patch.object(firmware.urllib.request,'build_opener',return_value=opener):self.assertEqual(firmware.read('10.42.0.32')['status'],'unavailable')
