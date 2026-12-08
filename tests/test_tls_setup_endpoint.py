import unittest
from unittest.mock import patch
from pathlib import Path
import test_api_panel_endpoint as baseline
from test_setup_tls import bundle
from setup_tls import import_bundle,destinations
from test_automatic_tls import public_test_chain

class TLSPreparationEndpointTests(unittest.TestCase):
    setUp=baseline.AIEndpointTests.setUp
    stop=baseline.AIEndpointTests.stop
    request=baseline.AIEndpointTests.request
    login=baseline.AIEndpointTests.login
    def test_prepare_requires_session_and_csrf_header(self):
        path='/api/setup/tls/prepare'
        self.assertEqual(self.request('POST',path,{}, {'X-Mini-Panel':'1'})[0],401)
        headers=self.login();headers.pop('X-Mini-Panel')
        self.assertEqual(self.request('POST',path,{},headers)[0],403)
        self.assertFalse((self.root/'assets').exists())
    def test_authenticated_prepare_generates_fixed_services_without_accepting_arbitrary_targets(self):
        import_bundle(bundle(),self.root);paths=destinations(self.root)
        host=next(h for h in paths if h!='assistant-s3-pa.googleapis.com');paths[host].unlink()
        headers=self.login();endpoint='/api/setup/tls/prepare'
        self.assertEqual(self.request('POST',endpoint,{'host':'arbitrary.example'},headers)[0],400)
        self.assertFalse(paths[host].exists())
        status,_,body=self.request('POST',endpoint,{},headers)
        self.assertEqual(status,200);self.assertEqual(body['tls']['prepared_hosts'],[host])
        self.assertTrue(paths[host].is_file());self.assertNotIn('PRIVATE KEY',str(body))
    def test_authenticated_empty_installation_needs_no_json_import(self):
        chain=public_test_chain()
        with patch('automatic_tls._public_chain',return_value=(tuple(chain.values()),{'issuer':'bundled','parent':'bundled','anchor':'bundled'})):
            status,_,body=self.request('POST','/api/setup/tls/prepare',{},self.login())
        self.assertEqual(status,200);self.assertTrue(body['tls']['automatic_initialized'])
        self.assertEqual(set(body['tls']['prepared_hosts']),set(destinations(self.root)))
        self.assertNotIn('PRIVATE KEY',str(body))
