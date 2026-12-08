"""Persistent local bootstrap replay transport. Caller authorizes TLS peer/SNI.

No outbound sockets, DNS, TLS context or credential logging. The replay matcher
supplies recorded response bytes; only structural request metadata is persisted.
"""
from dataclasses import dataclass, field
from collections import deque
from http import HTTPStatus
import re
import logging
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import RequestReceived, DataReceived, StreamEnded, StreamReset, ConnectionTerminated
import bootstrap_observer as observer

MAX_BODY = observer.MAX_BODY
MAX_HEADERS = observer.MAX_HEADERS
MAX_STREAMS = 32
MAX_RESPONSE = 4_000_000
MAX_PENDING = 8_000_000
SAFE_RESPONSE_HEADERS = frozenset(('content-type','content-encoding','content-language',
    'cache-control','vary','expires','etag','last-modified','content-disposition',
    'accept-ranges','content-range','retry-after','grpc-encoding','grpc-accept-encoding'))


def _safe_headers(headers):
    safe=[]
    for name,value in headers:
        name,value=str(name).lower(),str(value)
        if name in SAFE_RESPONSE_HEADERS and not any(c in value for c in '\r\n\0'):
            safe.append((name,value))
    if sum(len(k)+len(v) for k,v in safe)>MAX_HEADERS:
        raise ValueError('Recorded response headers exceed bound')
    return safe


def _choose(replay,host,method,path,content_type,body,headers=(),capture=None):
    # Match on a token-free path; query values never enter routing or metadata.
    if capture is not None:
        captured=capture.reply(host,method,path,content_type,body,headers)
        if captured is not None:
            return captured
    response=replay.match_response(host,urlsplit(path).path,body)
    if response is not None and response.request_method==method:
        if not isinstance(response.body,bytes) or len(response.body)>MAX_RESPONSE:
            raise ValueError('Recorded response body exceeds bound')
        return response
    status,kind,payload,operation=observer._response(host,method,path,content_type,body,True)
    return SimpleNamespace(status=status,headers=[('content-type',kind)],body=payload,
                           trailers=[],route_id=operation,request_method=method)


@dataclass
class Request:
    method: str
    path: str
    content_type: str
    grpc: bool
    body: bytearray=field(default_factory=bytearray)
    length: int=0
    matched: bool=False
    pending: bytes=b''
    offset: int=0
    trailers: list=field(default_factory=list)
    operation: str | None=None
    original_headers: list=field(default_factory=list,repr=False)


class BootstrapH2:
    """In-memory H2 state machine, independently testable without sockets."""
    def __init__(self,host,rootdir,replay,capture=None):
        self.host,self.rootdir,self.replay=host,rootdir,replay
        self.h2=H2Connection(config=H2Configuration(client_side=False,header_encoding='utf-8'))
        from speaker_transport_profiles import BOOTSTRAP_HOSTS
        if host in BOOTSTRAP_HOSTS:
            from legacy_h2_headers import normalize_outer_whitespace
            normalize_outer_whitespace(self.h2,lambda count:logging.info('[bootstrap-protocol] host=%s legacy_header_ows_normalized=%s',host,count))
        self.h2.initiate_connection()
        self.streams={}
        self.closed=False
        self.capture=capture
        self.completed=deque(maxlen=MAX_STREAMS)

    def outgoing(self):
        return self.h2.data_to_send()

    def _record(self,item,status,operation):
        endpoint={'/cast/cloudcast/device/register':'registration','/cast/orchestration/googleoauthtoken':'oauth','/cast/chromecast/device/baseconfig':'baseconfig'}.get(urlsplit(item.path).path,'other')
        logging.info('[bootstrap-request] host=%s endpoint=%s method=%s status=%s operation=%s',self.host,endpoint,item.method if item.method in ('GET','POST') else 'other',status,operation)
        observer._save(self.rootdir,self.host,item.method,item.path,item.content_type,
                       bytes(item.body),item.length,'h2',status,operation)

    def _reply(self,stream,request_body=None,reject_status=None):
        item=self.streams.get(stream)
        if item is None or item.matched:
            return
        item.matched=True
        body=bytes(item.body) if request_body is None else request_body
        response=None if reject_status else _choose(self.replay,self.host,item.method,item.path,item.content_type,body,
                                                    item.original_headers,self.capture)
        matched=response is not None and response.route_id is not None
        item.operation=response.route_id if response else None
        if item.grpc:
            status=200
            item.pending=response.body if matched else b''
            trailers=list(response.trailers) if matched else []
            # Unknown RPCs get genuine local gRPC UNAVAILABLE trailers.
            grpc_status=str(reject_status or ('0' if matched else '14'))
            for name,value in trailers:
                if str(name).lower()=='grpc-status':
                    grpc_status=str(value)
            item.trailers=[('grpc-status',grpc_status)]
            if not matched:
                item.trailers.append(('grpc-message','local bootstrap unavailable'))
        else:
            status=413 if reject_status else response.status
            item.pending=b'' if reject_status else response.body
            headers=[] if reject_status else _safe_headers(response.headers)
            headers=[(':status',str(status)),*headers,('content-length',str(len(item.pending)))]
            self.h2.send_headers(stream,headers)
        if sum(len(r.pending)-r.offset for r in self.streams.values())>MAX_PENDING:
            item.pending=b''
            item.trailers=[('grpc-status','8')] if item.grpc else []
            # Raw responses cannot change content-length after headers; reset them.
            if not item.grpc:
                self.h2.reset_stream(stream,error_code=11)
                self.streams.pop(stream,None)
        self._record(item,status,response.route_id if response else None)
        item.body.clear()

    def flush(self):
        for stream,item in list(self.streams.items()):
            if not item.matched:
                continue
            while item.offset<len(item.pending):
                available=min(self.h2.local_flow_control_window(stream),self.h2.max_outbound_frame_size,16384)
                if available<=0:
                    break
                end=min(len(item.pending),item.offset+available)
                last=end==len(item.pending) and not item.trailers
                self.h2.send_data(stream,item.pending[item.offset:end],end_stream=last)
                item.offset=end
            if item.offset==len(item.pending):
                if item.trailers:
                    self.h2.send_headers(stream,item.trailers,end_stream=True)
                elif not item.pending:
                    self.h2.end_stream(stream)
                self.completed.append((stream,item.operation,len(item.pending)))
                self.streams.pop(stream,None)

    def receive(self,data):
        if self.closed:
            return
        try:
            events=self.h2.receive_data(data)
        except Exception as error:
            detail=str(error)
            reason=('header_whitespace' if detail.startswith('Received header value surrounded by whitespace') else
                    'uppercase_header' if detail.startswith('Received uppercase header name') else
                    'illegal_header_value' if 'in header value:' in detail else
                    'illegal_header_name' if 'in header name:' in detail else
                    'invalid_h2_preface' if 'Invalid HTTP/2 preamble' in detail else 'other')
            logging.warning('[bootstrap-protocol] host=%s type=%s reason=%s',self.host,type(error).__name__,reason)
            raise
        for event in events:
            if isinstance(event,RequestReceived):
                if len(self.streams)>=MAX_STREAMS:
                    self.h2.reset_stream(event.stream_id,error_code=7)
                    continue
                if sum(len(k)+len(v) for k,v in event.headers)>MAX_HEADERS:
                    self.h2.reset_stream(event.stream_id,error_code=11)
                    continue
                headers=dict(event.headers)
                kind=headers.get('content-type','')
                item=Request(headers.get(':method',''),headers.get(':path',''),kind,
                             kind.lower().startswith('application/grpc'))
                if self.capture is not None:
                    from registration_capture_client import eligible
                    if eligible(self.host,item.method,item.path,item.content_type):
                        item.original_headers=list(event.headers)
                self.streams[event.stream_id]=item
                if item.grpc:
                    self.h2.send_headers(event.stream_id,[(':status','200'),('content-type','application/grpc')])
            elif isinstance(event,DataReceived):
                self.h2.acknowledge_received_data(event.flow_controlled_length,event.stream_id)
                item=self.streams.get(event.stream_id)
                if item is None or item.matched:
                    continue
                item.length+=len(event.data)
                item.body.extend(event.data[:MAX_BODY-len(item.body)])
                if item.length>MAX_BODY:
                    self._reply(event.stream_id,reject_status='8')
                elif item.grpc and len(item.body)>=5:
                    length=int.from_bytes(item.body[1:5],'big')
                    if item.body[0]>1 or length>MAX_BODY-5:
                        self._reply(event.stream_id,reject_status='8')
                    elif len(item.body)>=5+length:
                        self._reply(event.stream_id,bytes(item.body[:5+length]))
            elif isinstance(event,StreamEnded):
                self._reply(event.stream_id)
            elif isinstance(event,StreamReset):
                self.streams.pop(event.stream_id,None)
            elif isinstance(event,ConnectionTerminated):
                self.closed=True
        self.flush()


def _read_http1(connection):
    deadline=time.monotonic()+3
    pending=bytearray()
    while b'\r\n\r\n' not in pending:
        value=observer._receive(connection,min(4096,MAX_HEADERS+4-len(pending)),deadline)
        if not value:
            return None
        pending.extend(value)
        if len(pending)>MAX_HEADERS and b'\r\n\r\n' not in pending:
            raise ValueError('HTTP headers exceed bound')
    header,body=bytes(pending).split(b'\r\n\r\n',1)
    if len(header)>MAX_HEADERS:
        raise ValueError('HTTP headers exceed bound')
    lines=header.split(b'\r\n')
    method,path,version=lines[0].decode('ascii').split(' ')
    if version not in ('HTTP/1.0','HTTP/1.1') or not re.fullmatch('[A-Z]+',method):
        raise ValueError('Unsupported HTTP request line')
    selected={}
    for line in lines[1:]:
        name,separator,value=line.partition(b':')
        name=name.lower()
        if not separator:
            raise ValueError('Malformed HTTP header')
        if name in (b'content-length',b'content-type',b'transfer-encoding'):
            if name in selected:
                raise ValueError('Repeated HTTP framing header')
            selected[name]=value.strip()
    # Captured HTTP replays are length-delimited. Never match a partial chunked upload.
    if selected.get(b'transfer-encoding',b''):
        raise ValueError('Chunked bootstrap replay unsupported')
    length=int(selected.get(b'content-length',b'0'))
    if not 0<=length<=MAX_BODY:
        raise ValueError('HTTP body exceeds bound')
    while len(body)<length:
        value=observer._receive(connection,min(4096,length-len(body)),deadline)
        if not value:
            raise ValueError('Incomplete HTTP body')
        body+=value
    return method,path,selected.get(b'content-type',b'').decode('ascii',errors='replace'),body[:length]


def _http1(connection,host,rootdir,replay):
    try:
        request=_read_http1(connection)
        if request is None:
            return
        method,path,kind,body=request
        response=_choose(replay,host,method,path,kind,body)
        observer._save(rootdir,host,method,path,kind,body,len(body),'http1',response.status,response.route_id)
        headers=_safe_headers(response.headers)
        payload=response.body
        status=response.status
    except (ValueError,UnicodeError,TimeoutError):
        status,headers,payload=503,[('content-type','application/json')],observer.UNAVAILABLE
    reason=HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else 'Response'
    lines=[f'HTTP/1.1 {status} {reason}',*[f'{k}: {v}' for k,v in headers],
           f'content-length: {len(payload)}','connection: close','','']
    connection.sendall('\r\n'.join(lines).encode('ascii')+payload)


def serve_bootstrap_service(tls_socket,host,rootdir,replay,stop_event=None,capture=None,idle_timeout=0):
    """Own the accepted socket until EOF/stop; H2 stays open across unary RPCs."""
    stopped=lambda:stop_event is not None and stop_event.is_set()
    try:
        if stopped():
            return
        if getattr(tls_socket,'selected_alpn_protocol',lambda:None)()!='h2':
            _http1(tls_socket,host,rootdir,replay)
            return
        server=BootstrapH2(host,rootdir,replay,capture=capture)
        tls_socket.settimeout(5)
        tls_socket.sendall(server.outgoing())
        last_activity=time.monotonic()
        while not stopped() and not server.closed:
            if idle_timeout and time.monotonic()-last_activity>=idle_timeout:
                logging.info('[bootstrap-transport] host=%s idle_connection_closed',host)
                break
            try:
                tls_socket.settimeout(0.2)
                data=tls_socket.recv(65536)
            except TimeoutError:
                continue
            if not data:
                break
            last_activity=time.monotonic()
            server.receive(data)
            outgoing=server.outgoing()
            if outgoing:
                # A short receive poll must never become a write deadline.
                # Large public bootstrap replies take longer over Wi-Fi.
                tls_socket.settimeout(5)
                for offset in range(0,len(outgoing),65536):
                    if stopped():
                        return
                    tls_socket.sendall(outgoing[offset:offset+65536])
                logging.info('[bootstrap-transport] host=%s h2_bytes_written=%s',host,len(outgoing))
                while server.completed:
                    stream,operation,length=server.completed.popleft()
                    logging.info('[bootstrap-transport] response_written host=%s stream=%s operation=%s body_bytes=%s',
                                 host,stream,operation,length)
    finally:
        tls_socket.close()
