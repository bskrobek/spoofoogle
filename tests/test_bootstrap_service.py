"""In-memory H1/H2 replay tests; no networking, Mini actions or driver loading."""
import gzip
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import DataReceived, TrailersReceived, StreamEnded, ResponseReceived, ConnectionTerminated, PingAckReceived
from h2.settings import SettingCodes
import bootstrap_service as s


def grpc(body=b'\x08\x01'):
    return b'\0'+len(body).to_bytes(4,'big')+body


def response(body=None,method='POST',headers=None):
    return SimpleNamespace(status=200,headers=headers or [('content-type','application/grpc')],
                           body=grpc() if body is None else body,trailers=[('grpc-status','0')],
                           route_id='owned_capture',request_method=method)


class Replay:
    def __init__(self,value):
        self.value,self.calls=value,[]

    def match_response(self,host,path,body):
        self.calls.append((host,path,body))
        return self.value


class Socket:
    def __init__(self,chunks=(),protocol='http/1.1',on_recv=None):
        self.chunks=list(chunks)
        self.sent=bytearray()
        self.protocol,self.on_recv=protocol,on_recv
        self.closed,self.receives=False,0

    def selected_alpn_protocol(self):
        return self.protocol

    def settimeout(self,value):
        self.timeout=value

    def recv(self,count):
        self.receives+=1
        if self.on_recv:
            return self.on_recv()
        if not self.chunks:
            return b''
        value=self.chunks.pop(0)
        if len(value)>count:
            self.chunks.insert(0,value[count:])
        return value[:count]

    def sendall(self,data):
        self.sent.extend(data)

    def close(self):
        self.closed=True


class BootstrapServiceTests(unittest.TestCase):
    def setUp(self):
        self.original_save=s.observer._save
        self.saved=[]
        self.saver=patch.object(s.observer,'_save',side_effect=lambda *args:self.saved.append(args))
        self.saver.start()
        self.addCleanup(self.saver.stop)

    def session(self,replay,zero_window=False):
        client=H2Connection(config=H2Configuration(client_side=True,header_encoding='utf-8'))
        client.initiate_connection()
        if zero_window:
            client.update_settings({SettingCodes.INITIAL_WINDOW_SIZE:0})
        server=s.BootstrapH2('lycraservice-pa.googleapis.com','unused',replay)
        client.receive_data(server.outgoing())
        server.receive(client.data_to_send())
        client.receive_data(server.outgoing())
        return client,server

    def exchange(self,client,server):
        server.receive(client.data_to_send())
        return client.receive_data(server.outgoing())

    def request(self,client,stream,kind='application/grpc',path='/owned.RPC/Get',body=None,end=True):
        client.send_headers(stream,[(':method','POST'),(':scheme','https'),(':authority','lycraservice-pa.googleapis.com'),
                                    (':path',path),('content-type',kind),('authorization','Bearer SECRET-AUTH')])
        if body is not None:
            for offset in range(0,len(body),16384):
                client.send_data(stream,body[offset:offset+16384],end_stream=end and offset+16384>=len(body))

    def test_three_sequential_rpc_streams_without_goaway(self):
        replay=Replay(response())
        client,server=self.session(replay)
        for stream in (1,3,5):
            self.request(client,stream,body=grpc())
            events=self.exchange(client,server)
            self.assertEqual(b''.join(e.data for e in events if isinstance(e,DataReceived)),grpc())
            trailers=[dict(e.headers) for e in events if isinstance(e,TrailersReceived)]
            self.assertEqual(trailers,[{'grpc-status':'0'}])
            self.assertTrue(any(isinstance(e,StreamEnded) for e in events))
            self.assertFalse(any(isinstance(e,ConnectionTerminated) for e in events))
            self.assertFalse(server.closed)
        self.assertEqual(len(replay.calls),3)
        self.assertEqual(len(self.saved),3)
        self.assertEqual(server.streams,{})

    def test_fragmented_grpc_not_matched_before_complete_record(self):
        replay=Replay(response())
        client,server=self.session(replay)
        self.request(client,1)
        client.send_data(1,grpc()[:3])
        events=self.exchange(client,server)
        self.assertTrue(any(isinstance(e,ResponseReceived) for e in events))
        self.assertFalse(any(isinstance(e,(DataReceived,TrailersReceived)) for e in events))
        self.assertEqual(replay.calls,[])
        client.send_data(1,grpc()[3:])  # Unary response can precede client END_STREAM.
        events=self.exchange(client,server)
        self.assertEqual(len(replay.calls),1)
        self.assertTrue(any(isinstance(e,TrailersReceived) for e in events))
        client.end_stream(1)
        self.exchange(client,server)
        self.assertEqual(len(replay.calls),1)

    def test_ping_is_acknowledged_between_requests_without_closing(self):
        client,server=self.session(Replay(response()))
        client.ping(b'owned123')
        events=self.exchange(client,server)
        self.assertEqual([e.ping_data for e in events if isinstance(e,PingAckReceived)],[b'owned123'])
        self.assertFalse(server.closed)

    def test_zero_window_then_window_update_flushes_in_16k_frames(self):
        payload=grpc(b'x'*35000)
        replay=Replay(response(payload))
        client,server=self.session(replay,zero_window=True)
        self.request(client,1,body=grpc())
        events=self.exchange(client,server)
        self.assertFalse(any(isinstance(e,(DataReceived,TrailersReceived)) for e in events))
        self.assertIn(1,server.streams)
        client.increment_flow_control_window(40000,stream_id=1)
        events=self.exchange(client,server)
        chunks=[e.data for e in events if isinstance(e,DataReceived)]
        self.assertEqual(b''.join(chunks),payload)
        self.assertTrue(all(len(chunk)<=16384 for chunk in chunks))
        self.assertTrue(any(isinstance(e,TrailersReceived) for e in events))

    def test_raw_gzip_http_preserves_bytes_and_safe_headers(self):
        payload=gzip.compress(b'{"owned":"response"}')
        replay=Replay(response(payload,headers=[('content-type','application/json'),('content-encoding','gzip'),
                                              ('content-length','999'),('set-cookie','PRIVATE-COOKIE')]))
        client,server=self.session(replay)
        self.request(client,1,kind='application/octet-stream',path='/raw?token=QUERY-SECRET',body=b'input')
        events=self.exchange(client,server)
        headers=next(dict(e.headers) for e in events if isinstance(e,ResponseReceived))
        self.assertEqual(headers['content-encoding'],'gzip')
        self.assertEqual(headers['content-length'],str(len(payload)))
        self.assertNotIn('set-cookie',headers)
        self.assertEqual(b''.join(e.data for e in events if isinstance(e,DataReceived)),payload)
        self.assertEqual(replay.calls[0][1],'/raw')
        self.assertTrue(any(isinstance(e,StreamEnded) for e in events))

    def test_unknown_rpc_and_oversized_record_fail_without_replay(self):
        replay=Replay(None)
        client,server=self.session(replay)
        self.request(client,1,body=grpc())
        events=self.exchange(client,server)
        self.assertEqual(next(dict(e.headers)['grpc-status'] for e in events if isinstance(e,TrailersReceived)),'14')
        self.request(client,3,body=b'\0'+(s.MAX_BODY+1).to_bytes(4,'big'))
        events=self.exchange(client,server)
        self.assertEqual(next(dict(e.headers)['grpc-status'] for e in events if isinstance(e,TrailersReceived)),'8')
        self.assertEqual(len(replay.calls),1)

    def test_h1_wrong_method_falls_back_and_gcm_targeted_ack(self):
        replay=Replay(response(b'golden',headers=[('content-type','text/plain')]))
        socket=Socket([b'GET /known HTTP/1.1\r\nHost: www.googleapis.com\r\n\r\n'])
        s.serve_bootstrap_service(socket,'www.googleapis.com','unused',replay)
        self.assertTrue(bytes(socket.sent).startswith(b'HTTP/1.1 503'))
        self.assertNotIn(b'golden',socket.sent)
        self.assertTrue(socket.closed)
        form=b'app=owned&device=123&sender=456'
        socket=Socket([b'POST /c2dm/register3 HTTP/1.1\r\nContent-Type: application/x-www-form-urlencoded\r\n'+
                       f'Content-Length: {len(form)}\r\n\r\n'.encode()+form])
        s.serve_bootstrap_service(socket,'gcm-http.googleapis.com','unused',Replay(None))
        self.assertIn(b'HTTP/1.1 200',socket.sent)
        self.assertIn(s.observer.LOCAL_GCM_REGISTRATION,socket.sent)

    def test_h1_bounded_body_and_no_auth_or_query_values_persisted(self):
        form=b'private=SECRET-BODY&device=SECRET-DEVICE'
        header=(b'POST /owned?token=SECRET-QUERY HTTP/1.1\r\nAuthorization: Bearer SECRET-AUTH\r\n'
                b'Content-Type: application/x-www-form-urlencoded\r\n'+f'Content-Length: {len(form)}\r\n\r\n'.encode())
        replay=Replay(response(b'owned-response',headers=[('content-type','text/plain')]))
        socket=Socket([header[:12],header[12:]+form[:2],form[2:]])
        with tempfile.TemporaryDirectory(prefix='bootstrap-service-test-') as directory:
            with patch.object(s.observer,'_save',self.original_save), patch('privacy.settings', return_value={'diagnostic_capture': True}):
                s.serve_bootstrap_service(socket,'www.googleapis.com',directory,replay)
            reports=list(Path(directory).glob('bootstrap_*.json'))
            self.assertEqual(len(reports),1)
            report=reports[0].read_text()
            for private in ('SECRET-AUTH','SECRET-QUERY','SECRET-BODY','SECRET-DEVICE','Authorization'):
                self.assertNotIn(private,report)
            self.assertEqual(json.loads(report)['emulated_operation'],'owned_capture')
        self.assertIn(b'owned-response',socket.sent)

    def test_stop_event_closes_idle_h2_without_global_idle_deadline(self):
        stop=threading.Event()
        def idle():
            stop.set()
            raise TimeoutError('poll')
        socket=Socket(protocol='h2',on_recv=idle)
        s.serve_bootstrap_service(socket,'www.googleapis.com','unused',Replay(None),stop_event=stop)
        self.assertEqual(socket.receives,1)
        self.assertEqual(socket.timeout,0.2)
        self.assertTrue(socket.closed)

    def test_large_h2_reply_write_deadline_is_independent_of_short_receive_poll(self):
        client=H2Connection(config=H2Configuration(client_side=True,header_encoding='utf-8'))
        client.initiate_connection()
        client.update_settings({SettingCodes.INITIAL_WINDOW_SIZE:4_000_000})
        client.increment_flow_control_window(4_000_000)
        client.send_headers(1,[(':method','GET'),(':scheme','https'),
            (':authority','clients3.google.com'),(':path','/owned')],end_stream=True)
        payload=b'x'*2_800_000
        owned=response(payload,method='GET',headers=[('content-type','application/json')])
        owned.trailers=[]
        class SlowWifiSocket(Socket):
            def sendall(self,data):
                if len(data)>16384 and getattr(self,'timeout',0)<0.5:
                    raise TimeoutError('write needs longer than receive polling interval')
                super().sendall(data)
        connection=SlowWifiSocket([client.data_to_send()],protocol='h2')
        s.serve_bootstrap_service(connection,'clients3.google.com','unused',Replay(owned))
        events=client.receive_data(bytes(connection.sent))
        self.assertEqual(b''.join(event.data for event in events if isinstance(event,DataReceived)),payload)
        self.assertTrue(any(isinstance(event,StreamEnded) for event in events))
        self.assertTrue(connection.closed)

    def test_registration_capture_forwards_headers_transiently_without_recording_auth(self):
        from registration_capture_client import PATH
        class Capture:
            received=None
            def reply(self,host,method,path,kind,body,headers):
                self.received=(host,method,path,kind,body,headers)
                result=response(b'owned-registration-response',method='POST',
                                headers=[('content-type','application/protobuf')])
                result.trailers=[]
                return result
        capture=Capture()
        client=H2Connection(config=H2Configuration(client_side=True,header_encoding='utf-8'))
        client.initiate_connection()
        server=s.BootstrapH2('clients3.google.com','unused',Replay(None),capture=capture)
        client.receive_data(server.outgoing())
        server.receive(client.data_to_send())
        client.receive_data(server.outgoing())
        client.send_headers(1,[(':method','POST'),(':scheme','https'),(':authority','clients3.google.com'),
            (':path',PATH),('content-type','application/protobuf'),('authorization','SECRET-CAPTURE-AUTH')])
        client.send_data(1,b'\x0a\x02\x08\x01',end_stream=True)
        events=self.exchange(client,server)
        self.assertEqual(dict(capture.received[5])['authorization'],'SECRET-CAPTURE-AUTH')
        self.assertNotIn('SECRET-CAPTURE-AUTH',repr(self.saved))
        self.assertEqual(b''.join(event.data for event in events if isinstance(event,DataReceived)),
                         b'owned-registration-response')


if __name__=='__main__':
    unittest.main()
