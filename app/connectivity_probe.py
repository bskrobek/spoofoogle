"""Local generate_204 responder. No outbound requests or TLS client contexts.

The caller accepts/wraps TLS and routes only intended connectivity hostnames.
These replies emulate a connectivity check, not Internet availability.
"""
from collections import Counter
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import traceback
import threading
import time
from urllib.parse import urlsplit

from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import RequestReceived, DataReceived, ConnectionTerminated


_lock = threading.Lock()
_counts = Counter()
_KNOWN_HOSTS = frozenset(('connectivitycheck.gstatic.com',
                          'connectivitycheck.android.com',
                          'clients1.google.com', 'clients3.google.com', 'www.gstatic.com'))
_LEGACY_ROOT_HOSTS = frozenset(('clients1.google.com',))


def _hostname(host):
    name = str(host).lower()
    if ':' in name:
        name, separator, port = name.rpartition(':')
        if not port.isdigit():
            return ''
    return name


def _path(path):
    try:
        return urlsplit(path).path
    except ValueError:
        return ''


def counters():
    with _lock:
        return dict(_counts)


def _result(method, path, host, status, transport):
    # Do not log arbitrary headers, auth data, hostnames or query parameters.
    safe_host = _hostname(host)
    if safe_host not in _KNOWN_HOSTS:
        safe_host = 'other'
    with _lock:
        _counts['requests'] += 1
        _counts['status_' + str(status)] += 1
        if method == 'HEAD':
            _counts['head_requests'] += 1
    logging.info('[connectivity-probe] transport=%s method=%s path=%s host=%s status=%s',
                 transport, method if method in ('GET', 'HEAD') else 'other',
                 _path(path) if _path(path) in ('/generate_204', '/') else 'other', safe_host, status)


def _status(method, path, host=''):
    if method not in ('GET', 'HEAD'):
        return 405
    path = _path(path)
    if path == '/generate_204':
        return 204
    if path == '/' and _hostname(host) in _LEGACY_ROOT_HOSTS:
        return 200
    return 404


def _http1(connection):
    pending = bytearray()
    deadline = time.monotonic() + 3
    while b'\r\n\r\n' not in pending:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Connectivity HTTP request deadline')
        connection.settimeout(remaining)
        incoming = connection.recv(min(4096, 8193 - len(pending)))
        if not incoming:
            return
        pending.extend(incoming)
        if len(pending) > 8192:
            raise ValueError('Connectivity HTTP headers exceed limit')
    lines = bytes(pending).split(b'\r\n')
    try:
        method, path, version = lines[0].decode('ascii').split(' ')
        if version not in ('HTTP/1.0', 'HTTP/1.1'):
            raise ValueError('Invalid HTTP version')
        host = ''
        for line in lines[1:]:
            if line.lower().startswith(b'host:'):
                host = line[5:].strip().decode('ascii', errors='replace')
                break
        status = _status(method, path, host)
    except ValueError:
        method, path, host, status = '', '', '', 400
    reason = {200: 'OK', 204: 'No Content', 404: 'Not Found', 405: 'Method Not Allowed',
              400: 'Bad Request'}[status]
    response = (f'HTTP/1.1 {status} {reason}\r\nDate: {formatdate(usegmt=True)}\r\n'
                'Connection: close\r\n')
    if status != 204:response += 'Content-Length: 0\r\n'
    if status == 405:
        response += 'Allow: GET, HEAD\r\n'
    connection.sendall((response + '\r\n').encode('ascii'))
    _result(method, path, host, status, 'https-http1')


def _allow_legacy_probe_whitespace(h2):
    """Normalize outer SP/HTAB on regular values before strict H2 validation.

    This is limited to the fixed connectivity responder. Pseudo-headers,
    forbidden names and embedded NUL/CR/LF retain normal protocol validation.
    HPACK's dynamic table is untouched; no header name/value is logged.
    """
    decode=h2.decoder.decode
    def compatible_decode(*args,**kwargs):
        result=[];changed=0
        for header in decode(*args,**kwargs):
            name,value=header
            pseudo=name.startswith(b':') if isinstance(name,bytes) else name.startswith(':')
            trimmed=value if pseudo else value.strip(b' \t' if isinstance(value,bytes) else ' \t')
            if trimmed!=value:
                changed+=1
                header=(name,trimmed) if type(header) is tuple else type(header)(name,trimmed)
            result.append(header)
        if changed:
            with _lock:_counts['legacy_whitespace_normalized']+=changed
        return result
    h2.decoder.decode=compatible_decode


def _http2(connection):
    h2 = H2Connection(config=H2Configuration(client_side=False, header_encoding='utf-8'))
    _allow_legacy_probe_whitespace(h2)
    h2.initiate_connection()
    connection.sendall(h2.data_to_send())
    deadline = time.monotonic() + 3
    served = False
    while time.monotonic() < deadline:
        connection.settimeout(max(0.001, deadline - time.monotonic()))
        try:incoming = connection.recv(65536)
        except TimeoutError:
            if served:return
            raise
        if not incoming:
            return
        complete = False
        for event in h2.receive_data(incoming):
            if isinstance(event, RequestReceived):
                headers = dict(event.headers)
                method, path = headers.get(':method', ''), headers.get(':path', '')
                status = _status(method, path, headers.get(':authority', ''))
                response = [(':status', str(status)), ('date', formatdate(usegmt=True))]
                if status != 204:response.append(('content-length','0'))
                if status == 405:
                    response.append(('allow', 'GET, HEAD'))
                h2.send_headers(event.stream_id, response, end_stream=True)
                _result(method, path, headers.get(':authority', ''), status, 'https-h2')
                complete = True
            elif isinstance(event, DataReceived):
                h2.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
            elif isinstance(event, ConnectionTerminated):
                return
        if complete:served = True
        outgoing = h2.data_to_send()
        if outgoing:
            connection.sendall(outgoing)


def serve_connectivity(tls_socket):
    """Serve one TLS connectivity probe, closing the accepted socket on exit.

    ALPN h2 uses stateful H2; absent ALPN or http/1.1 uses HTTP/1. A three second
    socket timeout bounds waiting. The function never opens a client socket.
    """
    try:
        tls_socket.settimeout(3)
        alpn = getattr(tls_socket, 'selected_alpn_protocol', lambda: None)()
        if alpn == 'h2':
            _http2(tls_socket)
        elif alpn in (None, 'http/1.1'):
            _http1(tls_socket)
        else:
            raise ValueError('Unsupported connectivity ALPN')
    except Exception as error:
        with _lock:
            _counts['errors'] += 1
        detail=str(error)
        reason=('invalid_h2_preface' if 'Invalid HTTP/2 preamble' in detail else
                'connection_closed' if 'ConnectionState.CLOSED' in detail else
                'header_whitespace' if detail.startswith('Received header value surrounded by whitespace') else
                'uppercase_header' if detail.startswith('Received uppercase header name') else
                'illegal_header_value' if 'in header value:' in detail else
                'illegal_header_name' if 'in header name:' in detail else 'other')
        locations='>'.join(frame.name for frame in traceback.extract_tb(error.__traceback__)[-4:])
        logging.warning('[connectivity-probe] request failed type=%s reason=%s locations=%s',type(error).__name__,reason,locations)
        raise
    finally:
        tls_socket.close()


class _ProbeServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, address, allowed_peers):
        self.allowed_peers = frozenset(allowed_peers)
        self._closed = False
        super().__init__(address, _ProbeHandler)

    def verify_request(self, request, client_address):
        return client_address[0] in self.allowed_peers

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(3)
        return connection, address

    def close(self):
        if not self._closed:
            self._closed = True
            self.shutdown()
            self.server_close()


class _ProbeHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def _answer(self):
        status = _status(self.command, self.path, self.headers.get('Host', ''))
        self.send_response_only(status)
        self.send_header('Date', self.date_time_string())
        if status != 204:self.send_header('Content-Length', '0')
        self.send_header('Connection', 'close')
        if status == 405:
            self.send_header('Allow', 'GET, HEAD')
        self.end_headers()
        self.close_connection = True
        _result(self.command, self.path, self.headers.get('Host', ''), status, 'http')

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = do_PATCH = _answer

    def send_error(self, code, message=None, explain=None):
        # BaseHTTPRequestHandler uses 501 for unknown methods; the probe uses405.
        status = 405 if code == 501 else code
        self.send_response_only(status)
        self.send_header('Date', self.date_time_string())
        self.send_header('Content-Length', '0')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        _result(getattr(self, 'command', ''), getattr(self, 'path', ''), '', status, 'http')

    def log_message(self, *args):
        pass


def start_http_probe(bind_host='0.0.0.0', port=80,
                     allowed_peers=None):
    """Start a local HTTP responder; return a server with close()/server_address.

    This opens a listening socket only. No server starts on module import.
    """
    if allowed_peers is None:
        from network_environment import load
        from pathlib import Path
        try:mini=load(Path(__file__).resolve().parent).get('mini_ip')
        except (OSError,ValueError):mini=None
        allowed_peers=('127.0.0.1',)+( (mini,) if mini else () )
    server = _ProbeServer((bind_host, port), allowed_peers)
    threading.Thread(target=server.serve_forever, name='connectivity-http', daemon=True).start()
    return server
