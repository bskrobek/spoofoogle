"""Capture guards and fixed endpoint forwarding with a fake Google responder."""
import base64
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import registration_capture_server as s
from registration_capture_client import RegistrationCapture
from registration_capture_data import save_response


def pb(value):
    return bytes((10,len(value)))+value


REPLY=pb(pb(b'private-test-device-id'))
REQUEST=pb(pb(b'private-test-request'))


def message():
    return {'path':s.PATH+'?private=do-not-log',
        'headers':[[':authority','clients3.google.com'],['content-type','application/protobuf'],
                   ['authorization','private-test-auth'],['connection','keep-alive']],
        'body':base64.b64encode(REQUEST).decode()}


class FakeResponse:
    status=200
    headers={'Content-Type':'application/protobuf'}
    def __init__(self):
        self.data=io.BytesIO(REPLY)
    def __enter__(self):
        return self
    def __exit__(self,*args):
        pass
    def read(self,count):
        return self.data.read(count)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name)
        self.state={'pid':20,'running':True,'capture_registration':True,
            'bootstrap_window_active':True,'bootstrap_window_phase':'active','block_wan':False,
            'updated':1000,'expires_utc':datetime.fromtimestamp(1100,timezone.utc).isoformat()}
        self.runtime={'server_pid':10,'status':'running','registration_capture_enabled':True}
        self.write()

    def write(self):
        (self.root/'wan_stats.json').write_text(json.dumps(self.state))
        (self.root/'probe_state.json').write_text(json.dumps(self.runtime))

    def test_guard_closes_for_wrong_pid_stale_report_and_expired_window(self):
        self.assertEqual(s.guard_seconds(self.root,10,20,1000),100)
        self.assertEqual(s.guard_seconds(self.root,10,21,1000),0)
        self.assertEqual(s.guard_seconds(self.root,10,20,1004),0)
        self.state.update(updated=1100)
        self.write()
        self.assertEqual(s.guard_seconds(self.root,10,20,1100),0)
        self.state.update(bootstrap_window_active=False,updated=1000)
        self.write()
        self.assertEqual(s.guard_seconds(self.root,10,20,1000),0)

    def test_guard_fails_closed_on_missing_or_invalid_state(self):
        (self.root/'wan_stats.json').write_text('{')
        self.assertEqual(s.guard_seconds(self.root,10,20,1000),0)

    def test_only_fixed_google_path_and_protocol_body_are_forwardable(self):
        url,headers,body,method=s.request_data(message())
        self.assertEqual(url,s.URL+'?private=do-not-log')
        self.assertEqual(body,REQUEST)
        self.assertEqual(method,'POST')
        self.assertEqual(headers['accept-encoding'],'identity')
        self.assertNotIn('connection',headers)
        for path in ('https://attacker.example'+s.PATH,s.PATH+'/other','/speech.s3/anything'):
            value=message()
            value['path']=path
            with self.assertRaises(ValueError):
                s.request_data(value)

    def test_success_is_saved_once_and_replayed_without_second_upstream(self):
        capture=s.Capture(self.root,10,20,clock=lambda:1000)
        class Opener:
            calls=0
            def open(self,request,timeout):
                self.calls+=1
                return FakeResponse()
        opener=Opener()
        with patch.object(s.urllib.request,'build_opener',return_value=opener):
            self.assertEqual(capture.capture(message()).body,REPLY)
            self.assertEqual(capture.capture(message()).body,REPLY)
        self.assertEqual(opener.calls,1)
        self.assertTrue(capture.saved)
        report=json.dumps(capture.report())
        metadata=(self.root/'registration_response.metadata.json').read_text()
        for private in ('private-test-device','private-test-auth','do-not-log','private-test-request'):
            self.assertNotIn(private,report+metadata)

    def test_closed_window_never_opens_upstream(self):
        self.state['bootstrap_window_active']=False
        self.write()
        capture=s.Capture(self.root,10,20,clock=lambda:1000)
        with patch.object(s.urllib.request,'build_opener',side_effect=AssertionError('must not connect')):
            with self.assertRaises(PermissionError):
                capture.capture(message())
        self.assertEqual(capture.attempts,0)

    def test_live_baseconfig_is_forwarded_without_persisting_a_second_response(self):
        from test_public_baseconfig import body
        expected=body()
        class BaseResponse(FakeResponse):
            headers={'Content-Type':'application/json'}
            def __init__(self):
                self.data=io.BytesIO(expected)
        class Opener:
            def open(self,request,timeout):
                if request.method!='GET' or '/device/baseconfig' not in request.full_url:
                    raise AssertionError('wrong live bootstrap request')
                return BaseResponse()
        value={'method':'GET','path':s.BASECONFIG_PATH,'headers':[], 'body':''}
        capture=s.Capture(self.root,10,20,clock=lambda:1000)
        with patch.object(s.urllib.request,'build_opener',return_value=Opener()):
            response=capture.capture(value)
        self.assertEqual(response.body,expected)
        self.assertEqual(response.request_method,'GET')
        self.assertEqual(capture.baseconfig_attempts,1)
        self.assertFalse((self.root/'registration_response.body.bin').exists())
        self.assertFalse(capture.saved)

    def test_existing_local_capture_never_requires_helper_or_network(self):
        save_response(self.root,REPLY,{'content-type':'application/protobuf'})
        capture=RegistrationCapture(self.root)
        with patch('http.client.HTTPConnection',side_effect=AssertionError('no network')):
            response=capture.reply('clients3.google.com','POST',s.PATH,'application/protobuf',REQUEST,[])
        self.assertEqual(response.body,REPLY)
        self.assertIsNone(capture.reply('assistant-s3-pa.googleapis.com','POST',s.PATH,
                                       'application/protobuf',REQUEST,[]))

    def test_rejected_configuration_reports_reason_without_response_or_auth_values(self):
        class InvalidResponse(FakeResponse):
            headers={'Content-Type':'application/json'}
            def __init__(self):
                self.data=io.BytesIO(b'private-response-do-not-persist')
        class Opener:
            def open(self,request,timeout):
                return InvalidResponse()
        capture=s.Capture(self.root,10,20,clock=lambda:1000)
        value={'method':'GET','path':s.BASECONFIG_PATH,
               'headers':[['authorization','private-auth-value']], 'body':''}
        with patch.object(s.urllib.request,'build_opener',return_value=Opener()):
            with self.assertRaises(ValueError):
                capture.capture(value)
        self.assertEqual(capture.baseconfig_diagnostic['error_code'],'invalid_json')
        recorded=(self.root/'registration_capture_ready.json').read_text()
        self.assertNotIn('private-response',recorded)
        self.assertNotIn('private-auth',recorded)
        self.assertEqual(s.baseconfig_error_code(ValueError('private-secret')), 'unclassified_validation_failure')
        self.assertFalse((self.root/'registration_response.body.bin').exists())

    def test_live_config_accepts_negotiated_formats_without_weakening_public_cache(self):
        import gzip
        from registration_capture_client import validate_baseconfig
        from public_baseconfig import validate
        for content in (b'{"partial":true}', b')]}\'{"partial":true}'):
            validate_baseconfig(content)
            validate_baseconfig(gzip.compress(content),'gzip')
            with self.assertRaises(ValueError):
                validate(content)
        validate_baseconfig(b'\x0a\x03abc',content_type='application/protobuf')
        with self.assertRaises(ValueError):
            validate_baseconfig(b'<html>error</html>',content_type='text/html')
        with self.assertRaises(ValueError):
            validate_baseconfig(b'{}')

    def test_first_ipc_response_matches_saved_file_and_only_uses_loopback(self):
        token='synthetic-local-capture-token'
        (self.root/'registration_capture_bridge.json').write_text(json.dumps({
            'server_pid':os.getpid(),'port':12345,'token':token}))
        received={}
        root=self.root
        class LocalResponse:
            status=200
            def read(self,count):
                return REPLY
        class LocalConnection:
            def __init__(self,host,port,timeout):
                if host!='127.0.0.1' or port!=12345:
                    raise AssertionError('not a local IPC endpoint')
            def request(self,method,path,body,headers):
                received.update(method=method,path=path,body=json.loads(body),headers=headers)
            def getresponse(self):
                save_response(root,REPLY,{'content-type':'application/protobuf'})
                return LocalResponse()
            def close(self):
                pass
        capture=RegistrationCapture(self.root)
        with patch('http.client.HTTPConnection',LocalConnection):
            response=capture.reply('clients3.google.com','POST',s.PATH,'application/protobuf',
                REQUEST,[('content-type','application/protobuf')])
        self.assertEqual(response.body,REPLY)
        self.assertEqual(received['path'],'/capture-register')
        self.assertEqual(received['headers']['X-Local-Capture-Token'],token)
        self.assertEqual(received['body']['method'],'POST')
        self.assertNotIn(token,(self.root/'registration_response.metadata.json').read_text())

    def test_closed_helper_connection_falls_back_to_local_bootstrap(self):
        (self.root/'registration_capture_bridge.json').write_text(json.dumps({
            'server_pid':os.getpid(),'port':12345,'token':'synthetic-local-token'}))
        class ClosedConnection:
            def __init__(self,*args,**kwargs):
                pass
            def request(self,*args,**kwargs):
                raise ConnectionRefusedError('helper window ended')
            def close(self):
                pass
        with patch('http.client.HTTPConnection',ClosedConnection):
            self.assertIsNone(RegistrationCapture(self.root).reply('clients3.google.com','GET',
                s.BASECONFIG_PATH,'',b'',[]))


if __name__=='__main__':
    unittest.main()
