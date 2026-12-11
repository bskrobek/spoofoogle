"""Bounded owner-requested OAuth bootstrap for one managed speaker.

Only the fixed clients3 OAuth and device baseconfig endpoints are reachable.
The speaker's WAN block remains enabled. No request values or token is printed.
"""
import argparse,json,os,secrets,signal,time
from pathlib import Path
from http.server import ThreadingHTTPServer
from registration_capture_server import Capture,handler,atomic_json
from device_onboarding import key_for
from panel_data import read_json

CAPTURE_SECONDS = 300

def verified_profile(root,key):
    import re
    if not re.fullmatch('[a-f0-9]{16}',key):raise ValueError('Invalid speaker key')
    profile=read_json(root.parent/'runtime/device_profiles'/(key+'.json'),{})
    if key_for(profile.get('id'))!=key:raise ValueError('Profile identity mismatch')
    from network_environment import load,neighbor
    if neighbor(profile['ip'],load(root))!=profile['mac']:raise ValueError('LAN identity mismatch')
    return profile

def prepare_directory(root,key,profile):
    base=root.parent/'runtime/device_bootstrap';base.mkdir(exist_ok=True,parents=True)
    directory=base/key
    if directory.is_symlink() or not directory.resolve().is_relative_to(base.resolve()):raise ValueError('Unsafe bootstrap path')
    if not directory.exists():
        directory.mkdir(mode=0o700)
        atomic_json(directory/'identity.json',{k:profile[k] for k in ('id','mac','model')})
    identity=read_json(directory/'identity.json',{})
    if any(identity.get(k)!=profile.get(k) for k in ('id','mac','model')):raise ValueError('Bootstrap identity mismatch')
    return directory

class ManagedCapture(Capture):
    def __init__(self,root_app,key,profile,directory,pid,seconds):
        super().__init__(directory,pid,pid,oauth_only=True,allow_baseconfig=True,save_baseconfig=True)
        self.root_app=root_app;self.key=key;self.profile=profile
        self.oauth_deadline=time.monotonic()+seconds
    def remaining(self):
        root=self.root_app;key=self.key
        profile=read_json(root.parent/'runtime/device_profiles'/(key+'.json'),{})
        report=read_json(root.parent/'runtime/device_tests'/(key+'.json'),{})
        network=read_json(root.parent/'runtime/device_tests'/(key+'.network.json'),{})
        identity=read_json(self.root/'identity.json',{})
        if any(profile.get(k)!=self.profile.get(k) or identity.get(k)!=self.profile.get(k) for k in ('id','mac','model')):return 0
        if (profile.get('ip')!=self.profile.get('ip') or profile.get('state') not in ('active','testing') or report.get('state') not in ('active','testing')
                or not network.get('running') or network.get('pid')!=self.server_pid or not network.get('block_wan')
                or network.get('speaker_ip')!=profile.get('ip') or abs(time.time()-network.get('updated',0))>5
                or not report.get('network_health',{}).get('table_present')):return 0
        try:
            command=Path('/proc')/str(self.server_pid)/'cmdline'
            args=command.read_bytes().split(b'\0')
            if not any(a.endswith(b'/device_test_worker.py') for a in args) or key.encode() not in args:return 0
        except OSError:return 0
        return max(0,self.oauth_deadline-time.monotonic())

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--key',required=True);parser.add_argument('--seconds',type=int,default=CAPTURE_SECONDS)
    parser.add_argument('--prepare-only',action='store_true');args=parser.parse_args()
    if not 10<=args.seconds<=CAPTURE_SECONDS:raise ValueError('Capture window must be 10–300 seconds')
    os.umask(0o077)
    root=Path(__file__).resolve().parent
    profile=verified_profile(root,args.key);directory=prepare_directory(root,args.key,profile)
    if args.prepare_only:print(json.dumps({'prepared':True,'speaker_key':args.key}));return
    deadline=time.monotonic()+60
    while True:
        report=read_json(root.parent/'runtime/device_tests'/(args.key+'.json'),{})
        network=read_json(root.parent/'runtime/device_tests'/(args.key+'.network.json'),{})
        pid=network.get('pid')
        capture=ManagedCapture(root,args.key,profile,directory,pid,args.seconds)
        if pid and capture.remaining()>0:break
        if time.monotonic()>deadline:raise RuntimeError('Managed network not ready; no capture armed')
        time.sleep(.5)
    if (directory/'owned_oauth.metadata.json').exists():raise ValueError('Owned OAuth already cached; no overwrite')
    server=ThreadingHTTPServer(('127.0.0.1',0),handler(capture));server.daemon_threads=True;server.timeout=.5
    capture.port=server.server_address[1]
    bridge=directory/'registration_capture_bridge.json'
    atomic_json(bridge,{'port':capture.port,'token':capture.token,'server_pid':pid,'pid':os.getpid()})
    capture.save_report()
    print(json.dumps({'ready':True,'speaker_key':args.key,'seconds':args.seconds,'mini_wan_blocked':True}),flush=True)
    try:
        while capture.remaining()>0 and not capture.saved and capture.attempts<3:server.handle_request()
    finally:
        server.server_close()
        current=read_json(bridge,{})
        if current.get('pid')==os.getpid() and secrets.compare_digest(current.get('token',''),capture.token):bridge.unlink(missing_ok=True)
        report=capture.report();report['ready']=False;atomic_json(directory/'registration_capture_ready.json',report)
        print(json.dumps({'ready':False,'saved':capture.saved,'upstream_requests':capture.attempts,'http_status':capture.last_status,'error_type':capture.last_error}),flush=True)

if __name__=='__main__':
    def interrupted(*args):raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM,interrupted)
    try:main()
    except KeyboardInterrupt:pass
