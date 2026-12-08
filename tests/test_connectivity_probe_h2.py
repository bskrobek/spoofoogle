import unittest
from h2.connection import H2Connection
from h2.config import H2Configuration
from h2.events import ResponseReceived,StreamEnded,ConnectionTerminated
from h2.exceptions import ProtocolError
from connectivity_probe import serve_connectivity,counters
class FakeTLS:
 def __init__(self,data):self.input=[data];self.output=[];self.closed=False
 def selected_alpn_protocol(self):return 'h2'
 def settimeout(self,*args):pass
 def recv(self,*args):return self.input.pop(0) if self.input else b''
 def sendall(self,data):self.output.append(data)
 def close(self):self.closed=True
class ConnectivityH2Tests(unittest.TestCase):
 def request(self,extra=(),authority='connectivitycheck.gstatic.com'):
  client=H2Connection(config=H2Configuration(client_side=True,header_encoding='utf-8',normalize_outbound_headers=False,validate_outbound_headers=False))
  client.initiate_connection()
  client.send_headers(1,[(':method','HEAD'),(':scheme','https'),(':authority',authority),(':path','/generate_204'),*extra],end_stream=True)
  return client,FakeTLS(client.data_to_send())
 def test_valid_probe_returns_204_without_forcing_connection_shutdown(self):
  client,tls=self.request();serve_connectivity(tls)
  events=client.receive_data(b''.join(tls.output))
  response=next(e for e in events if isinstance(e,ResponseReceived))
  self.assertIn((':status','204'),response.headers)
  self.assertTrue(any(isinstance(e,StreamEnded) for e in events))
  self.assertFalse(any(isinstance(e,ConnectionTerminated) for e in events))
  self.assertNotIn('content-length',dict(response.headers))
  self.assertTrue(tls.closed)
 def test_second_probe_can_reuse_h2_connection(self):
  client,tls=self.request()
  client.send_headers(3,[(':method','HEAD'),(':scheme','https'),(':authority','connectivitycheck.gstatic.com'),(':path','/generate_204')],end_stream=True)
  tls.input.append(client.data_to_send())
  serve_connectivity(tls);events=client.receive_data(b''.join(tls.output))
  self.assertEqual([e.stream_id for e in events if isinstance(e,ResponseReceived)],[1,3])
  self.assertFalse(any(isinstance(e,ConnectionTerminated) for e in events))
 def test_http1_204_has_no_forbidden_content_length(self):
  tls=FakeTLS(b'HEAD /generate_204 HTTP/1.1\r\nHost: connectivitycheck.gstatic.com\r\n\r\n')
  tls.selected_alpn_protocol=lambda:'http/1.1'
  serve_connectivity(tls)
  raw=b''.join(tls.output)
  self.assertTrue(raw.startswith(b'HTTP/1.1 204'))
  self.assertNotIn(b'Content-Length:',raw)
 def test_outer_header_whitespace_is_compatible_without_relaxing_all_validation(self):
  client,tls=self.request([('user-agent',' legacy-probe\t')])
  before=counters().get('legacy_whitespace_normalized',0)
  serve_connectivity(tls);events=client.receive_data(b''.join(tls.output))
  self.assertIn((':status','204'),next(e for e in events if isinstance(e,ResponseReceived)).headers)
  self.assertEqual(counters()['legacy_whitespace_normalized'],before+1)
 def test_embedded_newline_is_still_rejected(self):
  _,tls=self.request([('user-agent','safe\r\nunsafe')])
  with self.assertRaises(ProtocolError):serve_connectivity(tls)
  self.assertTrue(tls.closed)
 def test_uppercase_name_is_still_rejected(self):
  _,tls=self.request([('User-Agent','value')])
  with self.assertRaises(ProtocolError):serve_connectivity(tls)
 def test_pseudo_header_whitespace_is_not_normalized(self):
  _,tls=self.request(authority=' connectivitycheck.gstatic.com ')
  with self.assertRaises(ProtocolError):serve_connectivity(tls)
if __name__=='__main__':unittest.main()
