"""Observe local bootstrap request structure and return temporary unavailable.

No client socket, DNS lookup, TLS context or outbound request is created here.
The caller owns peer/SNI authorization. Bodies, credentials and HTTP headers
are never persisted; only bounded field/key structure is written locally.
"""
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qsl, urlsplit
import uuid

from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import RequestReceived, DataReceived, StreamEnded, ConnectionTerminated
from s3_offline import fields

MAX_BODY = 65536
MAX_HEADERS = 16384
UNAVAILABLE = b'{"error":"bootstrap unavailable"}'
LOCAL_GCM_REGISTRATION = b'token=local-mini-assistant-registration'


def _key(value):
    return value if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,63}', value) else '<nonstandard-key>'


def _protobuf(data, depth=0):
    result = []
    for number, wire, value in fields(data):
        item = {'number': number, 'wire': wire}
        if isinstance(value, bytes):
            item['length'] = len(value)
            if depth < 4:
                try:
                    children = _protobuf(value, depth + 1)
                except ValueError:
                    children = []
                if children:
                    item['fields'] = children
        result.append(item)
    return result


def _structure(body, content_type):
    kind = content_type.lower().split(';', 1)[0]
    if kind == 'application/json':
        try:
            value = json.loads(body)
            def keys_only(value, depth=0):
                if depth > 5:
                    return {'kind': 'nested'}
                if isinstance(value, dict):
                    return {'kind': 'object', 'keys': {
                        _key(str(key)): keys_only(child, depth + 1)
                        for key, child in list(value.items())[:100]}}
                if isinstance(value, list):
                    return {'kind': 'array', 'items': [keys_only(v, depth + 1) for v in value[:10]]}
                return {'kind': 'value'}
            return keys_only(value)
        except (ValueError, RecursionError):
            return {'kind': 'unparsed_json'}
    if kind == 'application/x-www-form-urlencoded':
        try:
            return {'kind': 'form', 'keys': sorted(set(_key(key) for key, value in
                parse_qsl(body.decode('utf-8'), keep_blank_values=True, max_num_fields=200)))}
        except (ValueError, UnicodeError):
            return {'kind': 'unparsed_form'}
    if kind.startswith('application/grpc'):
        messages, offset = [], 0
        while offset + 5 <= len(body) and len(messages) < 30:
            compressed, size = body[offset], int.from_bytes(body[offset + 1:offset + 5], 'big')
            end = offset + 5 + size
            item = {'length': size, 'complete': end <= len(body), 'compressed': compressed != 0}
            if end <= len(body) and not compressed:
                try:
                    item['fields'] = _protobuf(body[offset + 5:end])
                except ValueError:
                    item['unparsed'] = True
            messages.append(item)
            if end > len(body):
                break
            offset = end
        return {'kind': 'grpc', 'messages': messages, 'observed_bytes': len(body)}
    if 'protobuf' in kind or 'proto' in kind:
        try:
            return {'kind': 'protobuf', 'fields': _protobuf(body)}
        except ValueError:
            return {'kind': 'unparsed_protobuf'}
    return {'kind': 'opaque', 'observed_bytes': len(body)}


def _response(host, method, path, content_type, body, emulate_gcm_registration):
    if (emulate_gcm_registration and host in ('gcm-http.googleapis.com', 'android.clients.google.com')
            and method == 'POST' and urlsplit(path).path == '/c2dm/register3'
            and content_type.lower().split(';', 1)[0].strip() == 'application/x-www-form-urlencoded'):
        try:
            pairs = parse_qsl(body.decode('utf-8'), keep_blank_values=True, max_num_fields=200)
            required = {key: [value for name, value in pairs if name == key]
                        for key in ('app', 'device', 'sender')}
            if all(len(values) == 1 and values[0].strip() for values in required.values()):
                return 200, 'text/plain', LOCAL_GCM_REGISTRATION, 'local_gcm_registration'
        except (ValueError, UnicodeError):
            pass
    return 503, 'application/json', UNAVAILABLE, None


def _save(rootdir, host, method, path, content_type, body, length, transport,
          response_status, emulated_operation=None):
    from privacy import settings
    if not settings()['diagnostic_capture']:
        return
    path = urlsplit(path).path  # Query values may contain tokens: never persist.
    report = {'host': host, 'method': method, 'path': path,
              'content_type': content_type.split(';', 1)[0],
              'body_length': length, 'observed_body_bytes': len(body),
              'structure': _structure(body, content_type), 'transport': transport,
              'response_status': response_status, 'emulated_operation': emulated_operation,
              'received_unix_ns': time.time_ns()}
    root = Path(rootdir)
    root.mkdir(parents=True, exist_ok=True)
    target = root / f'bootstrap_{time.time_ns()}_{uuid.uuid4().hex[:8]}.json'
    target.write_text(json.dumps(report, indent=2), encoding='utf-8')


def _receive(connection, count, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('Bootstrap request deadline')
    connection.settimeout(remaining)
    return connection.recv(count)


def _http1(connection, host, rootdir, emulate_gcm_registration=False):
    deadline, pending = time.monotonic() + 3, bytearray()
    while b'\r\n\r\n' not in pending:
        data = _receive(connection, min(4096, MAX_HEADERS + 1 - len(pending)), deadline)
        if not data:
            return
        pending.extend(data)
        if len(pending) > MAX_HEADERS and b'\r\n\r\n' not in pending:
            raise ValueError('Bootstrap headers exceed bound')
    header, body = bytes(pending).split(b'\r\n\r\n', 1)
    if len(header) > MAX_HEADERS:
        raise ValueError('Bootstrap headers exceed bound')
    lines = header.split(b'\r\n')
    method, path, version = lines[0].decode('ascii').split(' ')
    headers = {}
    for line in lines[1:]:
        key, separator, value = line.partition(b':')
        if separator and key.lower() in (b'content-type', b'content-length', b'transfer-encoding'):
            headers[key.lower()] = value.strip()
    content_type = headers.get(b'content-type', b'').decode('ascii', errors='replace')
    length = int(headers.get(b'content-length', b'0'))
    if length < 0:
        raise ValueError('Negative content length')
    if headers.get(b'transfer-encoding', b'').lower() == b'chunked':
        # Observe one bounded chunk, then fail temporarily; no need to consume
        # an unbounded upload in order to report this bootstrap API path.
        while b'\r\n' not in body and len(body) < MAX_BODY:
            try:
                data = _receive(connection, min(4096, MAX_BODY - len(body)), deadline)
            except TimeoutError:
                break
            if not data:
                break
            body += data
        first, separator, rest = body.partition(b'\r\n')
        chunk_size = int(first.split(b';', 1)[0], 16) if separator else 0
        while len(rest) < min(chunk_size, MAX_BODY):
            try:
                data = _receive(connection, min(4096, MAX_BODY - len(rest)), deadline)
            except TimeoutError:
                break
            if not data:
                break
            rest += data
        body, length = rest[:min(chunk_size, MAX_BODY)], chunk_size
    else:
        while len(body) < min(length, MAX_BODY):
            try:
                data = _receive(connection, min(4096, min(length, MAX_BODY) - len(body)), deadline)
            except TimeoutError:
                break
            if not data:
                break
            body += data
        body = body[:min(length, MAX_BODY)]
    status, response_type, payload, operation = _response(
        host, method, path, content_type, body, emulate_gcm_registration and len(body) == length)
    _save(rootdir, host, method, path, content_type, body, length, 'http1', status, operation)
    reason = 'OK' if status == 200 else 'Service Unavailable'
    response = (f'HTTP/1.1 {status} {reason}\r\nContent-Type: {response_type}\r\n'
                f'Content-Length: {len(payload)}\r\nConnection: close\r\n')
    if status == 503:
        response += 'Retry-After: 2\r\n'
    connection.sendall((response + '\r\n').encode('ascii') + payload)


def _http2(connection, host, rootdir, emulate_gcm_registration=False):
    h2 = H2Connection(config=H2Configuration(client_side=False, header_encoding='utf-8'))
    h2.initiate_connection()
    connection.sendall(h2.data_to_send())
    streams, finish = {}, False
    deadline = time.monotonic() + 3
    while not finish:
        try:
            data = _receive(connection, 65536, deadline)
        except TimeoutError:
            break
        if not data:
            break
        for event in h2.receive_data(data):
            if isinstance(event, RequestReceived):
                headers = dict(event.headers)
                content_type = headers.get('content-type', '')
                grpc = content_type.lower().startswith('application/grpc')
                streams[event.stream_id] = {'method': headers.get(':method', ''),
                    'path': headers.get(':path', ''), 'content_type': content_type,
                    'body': bytearray(), 'length': 0, 'grpc': grpc}
                if grpc:
                    h2.send_headers(event.stream_id, [(':status', '200'),
                                                      ('content-type', 'application/grpc')])
            elif isinstance(event, DataReceived):
                h2.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                item = streams[event.stream_id]
                item['length'] += len(event.data)
                item['body'].extend(event.data[:MAX_BODY - len(item['body'])])
                finish = True
            elif isinstance(event, StreamEnded):
                finish = True
            elif isinstance(event, ConnectionTerminated):
                return
        outgoing = h2.data_to_send()
        if outgoing:
            connection.sendall(outgoing)
    for stream, item in streams.items():
        if item['grpc']:
            _save(rootdir, host, item['method'], item['path'], item['content_type'],
                  bytes(item['body']), item['length'], 'h2', 200)
            h2.send_headers(stream, [('grpc-status', '14'),
                                    ('grpc-message', 'local bootstrap unavailable')], end_stream=True)
        else:
            status, response_type, payload, operation = _response(host, item['method'],
                item['path'], item['content_type'], bytes(item['body']),
                emulate_gcm_registration and len(item['body']) == item['length'])
            if h2.local_flow_control_window(stream) < len(payload):
                # Never acknowledge registration without delivering the token.
                status, response_type, payload, operation = 503, 'application/json', b'', None
            _save(rootdir, host, item['method'], item['path'], item['content_type'],
                  bytes(item['body']), item['length'], 'h2', status, operation)
            response = [(':status', str(status)), ('content-type', response_type),
                        ('content-length', str(len(payload)))]
            if status == 503:
                response.append(('retry-after', '2'))
            h2.send_headers(stream, response)
            # Diagnostic JSON is small. A zero-window peer still receives 503
            # headers; omit DATA rather than violating HTTP/2 flow control.
            if payload:
                h2.send_data(stream, payload, end_stream=True)
            else:
                h2.end_stream(stream)
    if streams:
        h2.close_connection(error_code=0)
    outgoing = h2.data_to_send()
    if outgoing:
        connection.sendall(outgoing)


def serve_bootstrap(tls_socket, host, rootdir, emulate_gcm_registration=False):
    """Observe one accepted TLS connection; caller authorizes peer and hostname."""
    try:
        if getattr(tls_socket, 'selected_alpn_protocol', lambda: None)() == 'h2':
            _http2(tls_socket, host, rootdir, emulate_gcm_registration)
        else:
            _http1(tls_socket, host, rootdir, emulate_gcm_registration)
    finally:
        tls_socket.close()
