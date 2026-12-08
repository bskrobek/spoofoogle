import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from h2.connection import H2Connection
from h2.config import H2Configuration
from h2.events import ResponseReceived
from h2.exceptions import ProtocolError
from bootstrap_service import BootstrapH2

class BootstrapHeaderTests(unittest.TestCase):
    def pair(self,host='clients3.google.com'):
        client=H2Connection(config=H2Configuration(client_side=True,header_encoding='utf-8',normalize_outbound_headers=False,validate_outbound_headers=False))
        client.initiate_connection()
        replay=Mock();replay.match_response.return_value=SimpleNamespace(status=200,headers=[('content-type','application/json')],body=b'{}',trailers=[],route_id='fixture',request_method='GET')
        server=BootstrapH2(host,'unused',replay)
        client.receive_data(server.outgoing());server.receive(client.data_to_send());client.receive_data(server.outgoing())
        return client,server,replay
    def request(self,client,server,stream=1,extra=(),authority='clients3.google.com'):
        client.send_headers(stream,[(':method','GET'),(':scheme','https'),(':authority',authority),(':path','/cast/chromecast/device/baseconfig'),*extra],end_stream=True)
        with patch('bootstrap_service.observer._save'):server.receive(client.data_to_send())
        return client.receive_data(server.outgoing())
    def test_clients3_legacy_whitespace_and_dynamic_table_reuse(self):
        client,server,replay=self.pair()
        for stream in (1,3):
            events=self.request(client,server,stream,[('user-agent',' legacy-agent\t')])
            self.assertIn((':status','200'),next(e for e in events if isinstance(e,ResponseReceived)).headers)
        self.assertEqual(replay.match_response.call_count,2)
    def test_embedded_control_characters_remain_invalid(self):
        for value in ('safe\r\nunsafe','safe\0unsafe'):
            client,server,_=self.pair()
            with self.assertRaises(ProtocolError):self.request(client,server,extra=[('user-agent',value)])
    def test_uppercase_name_remains_invalid(self):
        client,server,_=self.pair()
        with self.assertRaises(ProtocolError):self.request(client,server,extra=[('User-Agent','value')])
    def test_pseudo_header_is_not_trimmed(self):
        client,server,_=self.pair()
        with self.assertRaises(ProtocolError):self.request(client,server,authority=' clients3.google.com ')
    def test_other_bootstrap_hosts_retain_strict_behavior(self):
        client,server,_=self.pair('unsupported.example')
        with self.assertRaises(ProtocolError):self.request(client,server,extra=[('user-agent',' legacy ')])

    def test_gcm_legacy_header_is_also_supported(self):
        client,server,_=self.pair('gcm-http.googleapis.com')
        self.request(client,server,extra=[('user-agent',' legacy-agent ')],authority='gcm-http.googleapis.com')
    def test_idle_bootstrap_connection_is_closed(self):
        from bootstrap_service import serve_bootstrap_service
        sock=Mock();sock.selected_alpn_protocol.return_value='h2'
        with patch('bootstrap_service.time.monotonic',side_effect=[0,31]):
            serve_bootstrap_service(sock,'clients3.google.com','unused',Mock(),idle_timeout=30)
        sock.recv.assert_not_called();sock.close.assert_called_once()
