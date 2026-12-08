"""Pure in-memory bootstrap diagnostic tests; no sockets, Mini or WAN."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import ResponseReceived, TrailersReceived, StreamEnded, DataReceived
from h2.settings import SettingCodes
from bootstrap_observer import serve_bootstrap, MAX_BODY
from s3_offline import _vi, _grpc


class FakeSocket:
    def __init__(self, chunks, alpn=None, timeout_at_end=False):
        self.chunks = list(chunks)
        self.alpn = alpn
        self.timeout_at_end = timeout_at_end
        self.sent = []
        self.closed = False

    def settimeout(self, value):
        pass

    def selected_alpn_protocol(self):
        return self.alpn

    def recv(self, count):
        if not self.chunks:
            if self.timeout_at_end:
                raise TimeoutError('synthetic receive deadline')
            return b''
        value = self.chunks.pop(0)
        if len(value) > count:
            self.chunks.insert(0, value[count:])
            value = value[:count]
        return value

    def sendall(self, value):
        self.sent.append(value)

    def close(self):
        self.closed = True


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='bootstrap-unit-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        diagnostic = patch('privacy.settings', return_value={'diagnostic_capture': True})
        diagnostic.start()
        self.addCleanup(diagnostic.stop)

    def report(self):
        files = list(self.root.glob('bootstrap_*.json'))
        self.assertEqual(len(files), 1)
        raw = files[0].read_text(encoding='utf-8')
        for private in ('supersecret', 'Bearer', 'cookie-private', 'query-private'):
            self.assertNotIn(private, raw)
        return json.loads(raw)

    def http1(self, content_type, body, extra=b''):
        request = (b'POST /bootstrap/register?token=query-private HTTP/1.1\r\n'
                   b'Authorization: Bearer supersecret\r\nCookie: cookie-private\r\n'
                   b'Content-Type: ' + content_type.encode() + b'\r\nContent-Length: ' +
                   str(len(body)).encode() + b'\r\n' + extra + b'\r\n' + body)
        socket = FakeSocket([request])
        serve_bootstrap(socket, 'www.googleapis.com', self.root)
        self.assertTrue(socket.closed)
        self.assertIn(b'503 Service Unavailable', b''.join(socket.sent))
        self.assertIn(b'Retry-After: 2', b''.join(socket.sent))
        return self.report()

    def h2(self, content_type, body=None, timeout=False, zero_window=False):
        client = H2Connection(config=H2Configuration(client_side=True, header_encoding='utf-8'))
        client.initiate_connection()
        if zero_window:
            client.update_settings({SettingCodes.INITIAL_WINDOW_SIZE: 0})
        client.send_headers(1, [(':method', 'POST'), (':scheme', 'https'),
            (':authority', 'www.googleapis.com'), (':path', '/boot.Service/Register?token=query-private'),
            ('content-type', content_type), ('authorization', 'Bearer supersecret')],
            end_stream=body == b'')
        if body:
            client.send_data(1, body, end_stream=True)
        socket = FakeSocket([client.data_to_send()], 'h2', timeout_at_end=timeout)
        serve_bootstrap(socket, 'www.googleapis.com', self.root)
        self.assertTrue(socket.closed)
        return client.receive_data(b''.join(socket.sent))

    def test_http1_json_records_keys_without_values_or_headers(self):
        report = self.http1('application/json', b'{"token":"supersecret","nested":{"setting":42}}')
        self.assertEqual(report['path'], '/bootstrap/register')
        self.assertEqual(report['structure']['keys']['token'], {'kind': 'value'})
        self.assertIn('setting', report['structure']['keys']['nested']['keys'])

    def test_http1_form_records_only_keys(self):
        report = self.http1('application/x-www-form-urlencoded', b'token=supersecret&device=name')
        self.assertEqual(report['structure']['keys'], ['device', 'token'])

    def test_http1_body_is_bounded(self):
        report = self.http1('application/octet-stream', b'x' * (MAX_BODY + 100))
        self.assertEqual(report['body_length'], MAX_BODY + 100)
        self.assertEqual(report['observed_body_bytes'], MAX_BODY)

    def test_http1_incomplete_body_still_records_path_and_returns_503(self):
        socket = FakeSocket([b'POST /boot HTTP/1.1\r\nContent-Type: application/json\r\n'
                             b'Content-Length: 100\r\n\r\n{}'], timeout_at_end=True)
        serve_bootstrap(socket, 'www.googleapis.com', self.root)
        self.assertIn(b'503', b''.join(socket.sent))
        report = self.report()
        self.assertEqual(report['body_length'], 100)
        self.assertEqual(report['observed_body_bytes'], 2)

    def test_h2_grpc_uses_unavailable14_and_structure_without_values(self):
        secret = b'supersecret'
        body = _grpc(_vi((9 << 3) | 2) + _vi(len(secret)) + secret + b'\x10\x2a')
        events = self.h2('application/grpc+proto', body)
        self.assertEqual(dict(next(e.headers for e in events if isinstance(e, ResponseReceived)))[':status'], '200')
        self.assertEqual(dict(next(e.headers for e in events if isinstance(e, TrailersReceived)))['grpc-status'], '14')
        self.assertTrue(any(isinstance(e, StreamEnded) for e in events))
        report = self.report()
        self.assertEqual(report['path'], '/boot.Service/Register')
        schema = report['structure']['messages'][0]['fields']
        self.assertEqual(schema, [{'number': 9, 'wire': 2, 'length': 11}, {'number': 2, 'wire': 0}])

    def test_h2_grpc_deadline_without_body_returns14(self):
        events = self.h2('application/grpc', timeout=True)
        self.assertEqual(dict(next(e.headers for e in events if isinstance(e, TrailersReceived)))['grpc-status'], '14')
        self.assertEqual(self.report()['body_length'], 0)

    def test_h2_json_returns503_static_json(self):
        events = self.h2('application/json', b'{"token":"supersecret"}')
        self.assertEqual(dict(next(e.headers for e in events if isinstance(e, ResponseReceived)))[':status'], '503')
        data = b''.join(e.data for e in events if isinstance(e, DataReceived))
        self.assertEqual(json.loads(data), {'error': 'bootstrap unavailable'})
        self.report()

    def test_h2_zero_window_does_not_violate_flow_control_or_content_length(self):
        events = self.h2('application/json', b'{}', zero_window=True)
        headers = dict(next(e.headers for e in events if isinstance(e, ResponseReceived)))
        self.assertEqual(headers[':status'], '503')
        self.assertEqual(headers['content-length'], '0')
        self.assertTrue(any(isinstance(e, StreamEnded) for e in events))
        self.report()

    def registration_request(self, alpn, *, host='gcm-http.googleapis.com', method='POST',
                             path='/c2dm/register3', content_type='application/x-www-form-urlencoded',
                             body=b'app=supersecret&device=supersecret&sender=supersecret',
                             enabled=True, zero_window=False):
        case_root = self.root / ('case_' + str(len(list(self.root.iterdir()))))
        if alpn == 'h2':
            client = H2Connection(config=H2Configuration(client_side=True, header_encoding='utf-8'))
            client.initiate_connection()
            if zero_window:
                client.update_settings({SettingCodes.INITIAL_WINDOW_SIZE: 0})
            client.send_headers(1, [(':method', method), (':scheme', 'https'),
                (':authority', host), (':path', path), ('content-type', content_type),
                ('authorization', 'Bearer supersecret'), ('cookie', 'cookie-private')])
            client.send_data(1, body, end_stream=True)
            socket = FakeSocket([client.data_to_send()], 'h2')
            serve_bootstrap(socket, host, case_root, emulate_gcm_registration=enabled)
            events = client.receive_data(b''.join(socket.sent))
            headers = dict(next(e.headers for e in events if isinstance(e, ResponseReceived)))
            status = int(headers.pop(':status'))
            payload = b''.join(e.data for e in events if isinstance(e, DataReceived))
            self.assertTrue(any(isinstance(e, StreamEnded) for e in events))
        else:
            request = (f'{method} {path} HTTP/1.1\r\nHost: {host}\r\n'
                f'Content-Type: {content_type}\r\nContent-Length: {len(body)}\r\n'
                'Authorization: Bearer supersecret\r\nCookie: cookie-private\r\n\r\n').encode() + body
            socket = FakeSocket([request])
            serve_bootstrap(socket, host, case_root, emulate_gcm_registration=enabled)
            response, separator, payload = b''.join(socket.sent).partition(b'\r\n\r\n')
            lines = response.decode('ascii').split('\r\n')
            status = int(lines[0].split()[1])
            headers = {key.lower(): value.strip() for key, value in
                       (line.split(':', 1) for line in lines[1:])}
        self.assertTrue(socket.closed)
        self.assertEqual(int(headers['content-length']), len(payload))
        files = list(case_root.glob('bootstrap_*.json'))
        self.assertEqual(len(files), 1)
        saved = files[0].read_text(encoding='utf-8')
        for private in ('supersecret', 'Bearer', 'cookie-private', 'query-private',
                        'local-mini-assistant-registration'):
            self.assertNotIn(private, saved)
        report = json.loads(saved)
        self.assertEqual(report['response_status'], status)
        return status, headers, payload, report

    def test_optin_registration_ack_h1_and_h2_exact_body_without_newline(self):
        for alpn in (None, 'h2'):
            with self.subTest(alpn=alpn):
                status, headers, payload, report = self.registration_request(alpn)
                self.assertEqual(status, 200)
                self.assertEqual(headers['content-type'], 'text/plain')
                self.assertEqual(payload, b'token=local-mini-assistant-registration')
                self.assertNotIn(b'\n', payload)
                self.assertNotIn('retry-after', headers)
                self.assertEqual(report['emulated_operation'], 'local_gcm_registration')
                self.assertEqual(report['structure']['keys'], ['app', 'device', 'sender'])

    def test_observed_android_registration_h1_h2_and_host_boundary(self):
        for alpn in (None, 'h2'):
            with self.subTest(alpn=alpn):
                status, headers, payload, report = self.registration_request(
                    alpn, host='android.clients.google.com')
                self.assertEqual(status, 200)
                self.assertEqual(payload, b'token=local-mini-assistant-registration')
                self.assertEqual(report['emulated_operation'], 'local_gcm_registration')
                self.assertEqual(report['structure']['keys'], ['app', 'device', 'sender'])
                for host in ('android.clients.google.com.attacker.example',
                             'prefixandroid.clients.google.com'):
                    status, headers, payload, report = self.registration_request(alpn, host=host)
                    self.assertEqual(status, 503)
                    self.assertNotIn(b'token=', payload)

    def test_registration_gates_host_method_path_type_and_required_values(self):
        changes = [
            {'host': 'www.googleapis.com'}, {'method': 'GET'},
            {'path': '/c2dm/other'}, {'content_type': 'application/json'},
            {'body': b'app=supersecret&device=&sender=supersecret'},
            {'body': b'app=supersecret&device=supersecret'}, {'enabled': False},
        ]
        for alpn in (None, 'h2'):
            for change in changes:
                with self.subTest(alpn=alpn, keys=list(change)):
                    status, headers, payload, report = self.registration_request(alpn, **change)
                    self.assertEqual(status, 503)
                    self.assertEqual(headers['retry-after'], '2')
                    self.assertIsNone(report['emulated_operation'])
                    self.assertNotIn(b'token=', payload)

    def test_registration_zero_window_does_not_ack_without_delivering_token(self):
        status, headers, payload, report = self.registration_request('h2', zero_window=True)
        self.assertEqual(status, 503)
        self.assertEqual(payload, b'')
        self.assertIsNone(report['emulated_operation'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
