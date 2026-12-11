"""One bounded owned-Mini registration capture; separate from the S3 process.

Only a fixed Google HTTPS endpoint is reachable. No incoming request/header
values are logged or stored. The approved successful response remains local.
"""
import argparse
import base64
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import threading
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from cached_s3_nat import server_alive
from registration_capture_client import HOST, PATH, BASECONFIG_PATH, OAUTH_PATH

MAX_INPUT=200_000
MAX_BODY=65_536
MAX_REPLY=4_000_000
URL='https://clients3.google.com/cast/cloudcast/device/register'
DROP_HEADERS=frozenset(('host','content-length','connection','transfer-encoding','upgrade',
    'keep-alive','proxy-authorization','proxy-authenticate','te','trailer','accept-encoding'))


def baseconfig_error_code(error):
    # Never report arbitrary exception messages: JSON errors may include input.
    if isinstance(error,json.JSONDecodeError):
        return 'invalid_json'
    known={
        'Invalid public configuration size':'invalid_size',
        'Missing expected XSSI prefix':'missing_xssi_prefix',
        'Duplicate configuration field':'duplicate_json_field',
        'Nonstandard JSON constant':'nonstandard_json_constant',
        'Invalid public configuration encoding':'invalid_encoding',
        'Missing applications list':'missing_applications',
        'Missing enabled app IDs':'missing_enabled_app_ids',
        'Invalid application entries':'invalid_applications',
        'Invalid enabled app IDs':'invalid_enabled_app_ids',
        'Refusing an empty application configuration':'empty_configuration',
        'Invalid bounded bootstrap encoding':'invalid_compression',
        'Unsupported bootstrap encoding':'unsupported_compression',
        'Unsupported live configuration content type':'unsupported_content_type',
    }
    return known.get(str(error),'unclassified_validation_failure')


def atomic_json(path,value):
    descriptor,name=tempfile.mkstemp(prefix='.registration_state_',dir=path.parent)
    pending=Path(name)
    try:
        with os.fdopen(descriptor,'w',encoding='utf-8') as output:
            json.dump(value,output,indent=2)
        for attempt in range(20):
            try:
                pending.replace(path)
                return
            except PermissionError:
                if attempt==19:
                    raise
                time.sleep(0.05)
    finally:
        if pending.exists():
            pending.unlink()


def guard_seconds(root,server_pid,forwarder_pid,now=None):
    now=time.time() if now is None else now
    try:
        state=json.loads((root/'wan_stats.json').read_text(encoding='utf-8-sig'))
        runtime=json.loads((root/'probe_state.json').read_text(encoding='utf-8-sig'))
        expiry=datetime.fromisoformat(state['expires_utc']).timestamp()
    except (OSError,ValueError,TypeError,KeyError):
        return 0
    if (state.get('pid')!=forwarder_pid or not state.get('running')
            or not state.get('capture_registration') or not state.get('bootstrap_window_active')
            or state.get('bootstrap_window_phase')!='active' or state.get('block_wan')
            or runtime.get('server_pid')!=server_pid or runtime.get('status')!='running'
            or not runtime.get('registration_capture_enabled')
            or now-state.get('updated',0)>3 or state.get('updated',now)>now+1):
        return 0
    return max(0,min(150,expiry-now))


def request_data(value,oauth_only=False,allow_baseconfig=False):
    if not isinstance(value,dict):
        raise ValueError('Invalid capture IPC message')
    path=value.get('path','')
    method=value.get('method','POST')
    parts=urlsplit(path)
    allowed=(('POST',OAUTH_PATH),) if oauth_only else (('POST',PATH),('GET',BASECONFIG_PATH))
    if oauth_only and allow_baseconfig:allowed+=(("GET",BASECONFIG_PATH),)
    if (parts.scheme or parts.netloc or parts.fragment or (method,parts.path) not in allowed):
        raise ValueError('Wrong registration endpoint')
    raw=base64.b64decode(value['body'],validate=True)
    if len(raw)>MAX_BODY or (method=='POST' and not raw) or (method=='GET' and raw):
        raise ValueError('Invalid registration input length')
    if method=='POST' and not oauth_only:
        from s3_offline import fields
        parsed=fields(raw)
        if len(parsed)!=1 or parsed[0][:2]!=(1,2) or not parsed[0][2]:
            raise ValueError('Unexpected owned registration request shape')
    headers={}
    size=0
    pairs=value.get('headers',[])
    if not isinstance(pairs,list) or len(pairs)>100:
        raise ValueError('Invalid registration header list')
    for pair in pairs:
        if not isinstance(pair,(list,tuple)) or len(pair)!=2:
            raise ValueError('Invalid registration header pair')
        name,item=pair
        if not isinstance(name,str) or not isinstance(item,str):
            raise ValueError('Invalid registration header type')
        size+=len(name)+len(item)
        if size>16384 or any(c in name+item for c in '\r\n\0'):
            raise ValueError('Invalid registration header framing')
        if name.startswith(':') or name.lower() in DROP_HEADERS:
            continue
        if not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+",name):
            raise ValueError('Invalid registration header name')
        if name.lower() in headers:
            raise ValueError('Duplicate registration header')
        headers[name.lower()]=item
    if method=='POST' and headers.get('content-type','').split(';',1)[0] not in ('application/protobuf','application/x-protobuf'):
        raise ValueError('Wrong registration content type')
    headers['accept-encoding']='identity'
    return 'https://clients3.google.com'+parts.path+('?' + parts.query if parts.query else ''),headers,raw,method


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


class Capture:
    def __init__(self,root,server_pid,forwarder_pid,clock=time.time,save_baseconfig=False,oauth_only=False,allow_baseconfig=False):
        self.root,self.server_pid,self.forwarder_pid=Path(root),server_pid,forwarder_pid
        self.clock=clock
        self.lock=threading.Lock()
        self.token=secrets.token_urlsafe(32)
        self.attempts=0
        self.baseconfig_attempts=0
        self.saved=False
        self.last_status=None
        self.last_error=None
        self.port=None
        self.baseconfig_diagnostic=None
        self.save_baseconfig=save_baseconfig
        self.baseconfig_saved=False
        self.oauth_only=oauth_only
        self.allow_baseconfig=allow_baseconfig
        self.oauth_deadline=time.monotonic()+600
        self.oauth_started=False

    def report(self):
        return {'ready':True,'pid':os.getpid(),'port':self.port,'server_pid':self.server_pid,
            'forwarder_pid':self.forwarder_pid,'capture_saved':self.saved,
            'upstream_requests':self.attempts+self.baseconfig_attempts,
            'registration_upstream_requests':self.attempts,'baseconfig_upstream_requests':self.baseconfig_attempts,
            'last_upstream_status':self.last_status,
            'last_error_type':self.last_error,
            'baseconfig_diagnostic':self.baseconfig_diagnostic,
            'baseconfig_saved':self.baseconfig_saved,
            'oauth_only':self.oauth_only,'oauth_started':self.oauth_started}

    def remaining(self):
        if not self.oauth_only:
            return guard_seconds(self.root,self.server_pid,self.forwarder_pid,self.clock())
        try:
            state=json.loads((self.root/'wan_stats.json').read_text(encoding='utf-8-sig'))
            runtime=json.loads((self.root/'probe_state.json').read_text(encoding='utf-8-sig'))
            if (state.get('pid')!=self.forwarder_pid or not state.get('running') or not state.get('block_wan')
                    or abs(self.clock()-state.get('updated',0))>3
                    or runtime.get('server_pid')!=self.server_pid or runtime.get('status')!='running'
                    or not runtime.get('registration_capture_enabled')):
                return 0
        except (OSError,ValueError,TypeError):
            return 0
        return max(0,self.oauth_deadline-time.monotonic())

    def save_report(self):
        try:
            atomic_json(self.root/'registration_capture_ready.json',self.report())
        except OSError:
            pass  # Reporting cannot abort a response or weaken the window guard.

    def capture(self,value):
        from registration_capture_data import load_response, save_response
        with self.lock:
            if self.saved and isinstance(value,dict) and value.get('method','POST')=='POST':
                # Validate scope even when returning private cached data; this
                # does not open a new upstream request after the window closes.
                request_data(value,self.oauth_only,self.allow_baseconfig)
                if self.oauth_only:
                    from owned_oauth_data import load
                    return load(self.root)
                return load_response(self.root)
            remaining=self.remaining()
            if remaining<2:
                raise PermissionError('Capture window inactive or request limit reached')
            url,headers,body,method=request_data(value,self.oauth_only,self.allow_baseconfig)
            if self.oauth_only and method=='POST' and not self.oauth_started:
                self.oauth_deadline=min(self.oauth_deadline,time.monotonic()+150)
                self.oauth_started=True
                remaining=min(remaining,150)
            if method=='POST':
                if self.attempts>=3:
                    raise PermissionError('Registration request limit reached')
                self.attempts+=1
            else:
                if self.baseconfig_attempts>=3:
                    raise PermissionError('Baseconfig request limit reached')
                self.baseconfig_attempts+=1
            self.save_report()
            request=urllib.request.Request(url,data=body if method=='POST' else None,headers=headers,method=method)
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
            deadline=time.monotonic()+min(10,remaining-0.5)
            try:
                with opener.open(request,timeout=min(10,remaining-0.5)) as response:
                    self.last_status=response.status
                    if response.status!=200:
                        raise ValueError('Unsuccessful registration response')
                    chunks=[]
                    length=0
                    while True:
                        if time.monotonic()>=deadline:
                            raise TimeoutError('Registration capture deadline')
                        chunk=response.read(min(65536,MAX_REPLY+1-length))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        length+=len(chunk)
                        if length>MAX_REPLY:
                            raise ValueError('Registration response exceeds bound')
                    raw=b''.join(chunks)
                    selected={'content-type':response.headers.get('Content-Type',''),
                              'content-encoding':response.headers.get('Content-Encoding','')}
                if method=='GET':
                    from registration_capture_client import validate_baseconfig
                    from registration_capture_data import Response
                    try:
                        validate_baseconfig(raw,selected['content-encoding'],selected['content-type'])
                    except ValueError as error:
                        self.baseconfig_diagnostic={
                            'body_bytes':len(raw),
                            'error_code':baseconfig_error_code(error)}
                        raise
                    self.baseconfig_diagnostic={'body_bytes':len(raw),'error_code':None}
                    if self.save_baseconfig and not self.baseconfig_saved:
                        from live_baseconfig_data import save
                        save(self.root,raw,selected)
                        self.baseconfig_saved=True
                    outgoing=[('content-type',selected['content-type'])]
                    if selected['content-encoding']:
                        outgoing.append(('content-encoding',selected['content-encoding']))
                    self.last_error=None
                    return Response(body=raw,headers=outgoing,
                        route_id='live_google_baseconfig',request_method='GET')
                if self.oauth_only:
                    from owned_oauth_data import save,load
                    save(self.root,raw,selected)
                    self.saved=True
                    self.last_error=None
                    return load(self.root)
                save_response(self.root,raw,selected)
                self.saved=True
                self.last_error=None
                return load_response(self.root)
            except urllib.error.HTTPError as error:
                self.last_status=error.code
                self.last_error=type(error).__name__
                raise ValueError('Registration upstream rejected request') from None
            except Exception as error:
                self.last_error=type(error).__name__
                raise
            finally:
                self.save_report()


def handler(capture):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def do_POST(self):
            self.connection.settimeout(12)
            status,raw,headers=503,b'{"error":"capture unavailable"}',{}
            try:
                supplied=self.headers.get('X-Local-Capture-Token','')
                if self.path!='/capture-register' or not secrets.compare_digest(supplied,capture.token):
                    raise PermissionError('Unauthorized local capture request')
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=MAX_INPUT or self.headers.get('Transfer-Encoding'):
                    raise ValueError('Invalid local capture framing')
                value=json.loads(self.rfile.read(length))
                reply=capture.capture(value)
                status,raw,headers=200,reply.body,dict(reply.headers)
            except Exception as error:
                capture.last_error=type(error).__name__
                capture.save_report()  # No exception messages or private input.
            self.send_response(status)
            for name in ('content-type','content-encoding'):
                if headers.get(name):
                    self.send_header(name,headers[name])
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    return Handler


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--server-pid',type=int,required=True)
    parser.add_argument('--forwarder-pid',type=int,required=True)
    parser.add_argument('--save-baseconfig',action='store_true',help='Explicit owner authorization required to persist device configuration')
    parser.add_argument('--oauth-only',action='store_true',help='PC-only bounded OAuth fetch; Mini WAN remains blocked')
    args=parser.parse_args()
    if not server_alive(args.server_pid) or not server_alive(args.forwarder_pid):
        raise RuntimeError('Expected native backend and forwarder must be running')
    capture=Capture(args.root,args.server_pid,args.forwarder_pid,save_baseconfig=args.save_baseconfig,oauth_only=args.oauth_only)
    server=ThreadingHTTPServer(('127.0.0.1',0),handler(capture))
    server.daemon_threads=True
    server.timeout=0.5
    capture.port=server.server_address[1]
    atomic_json(args.root/'registration_capture_bridge.json',{
        'port':capture.port,'token':capture.token,'server_pid':args.server_pid,'pid':os.getpid()})
    capture.save_report()
    print(json.dumps(capture.report()),flush=True)
    deadline=time.monotonic()+750
    try:
        while time.monotonic()<deadline and server_alive(args.server_pid) and server_alive(args.forwarder_pid):
            try:
                state=json.loads((args.root/'wan_stats.json').read_text(encoding='utf-8-sig'))
            except (OSError,ValueError):
                time.sleep(0.2)
                continue
            if args.oauth_only and (capture.saved or time.monotonic()>=capture.oauth_deadline):
                break
            if not args.oauth_only and state.get('bootstrap_window_phase') in ('closed','arm_expired'):
                break
            server.handle_request()
    finally:
        server.server_close()
        report=capture.report()
        report['ready']=False
        atomic_json(args.root/'registration_capture_ready.json',report)


if __name__=='__main__':
    main()
