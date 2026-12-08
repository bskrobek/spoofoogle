"""Run the full source suite in a disposable tree, without LAN or service mutations."""
import ipaddress,json,os,signal,socket,subprocess,sys,shutil,tempfile,time,unittest
from pathlib import Path
source=Path(__file__).resolve().parents[1]
if sys.version_info<(3,12):raise SystemExit('Python 3.12+ required')
case=Path(tempfile.mkdtemp(prefix='mini-release-audit-'))
from build_source import selected_files
for name,data in selected_files(source):
    target=case/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)

home=case/'test-home';home.mkdir();temporary=case/'temporary';temporary.mkdir()
(case/'.venv').symlink_to(sys.prefix,target_is_directory=True)
for key in list(os.environ):
    if key not in ('PATH','LANG','LC_ALL','TZ'):os.environ.pop(key,None)
os.environ.update(HOME=str(home),TMPDIR=str(temporary),XDG_CACHE_HOME=str(home/'cache'),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(case/'app'))
tempfile.tempdir=str(temporary)
os.chdir(case)
sys.path.insert(0,str(case/'app'));sys.path.insert(0,str(case/'tests'))
blocked=[]
def local(host):
    if host in ('localhost',None,''):return True
    try:return ipaddress.ip_address(host.split('%',1)[0]).is_loopback
    except (ValueError,AttributeError):return False
original_socket=socket.socket;original_lookup=socket.getaddrinfo
class IsolatedSocket(original_socket):
    def __init__(self,family=socket.AF_INET,type=socket.SOCK_STREAM,proto=0,fileno=None):
        if family==getattr(socket,'AF_PACKET',-1) or family in (socket.AF_INET,socket.AF_INET6) and type&15==socket.SOCK_RAW:
            blocked.append('raw_socket');raise PermissionError('Raw network disabled in isolated tests')
        super().__init__(family,type,proto,fileno=fileno)
    def connect(self,address):
        if self.family in (socket.AF_INET,socket.AF_INET6) and not local(address[0]):
            blocked.append('external_connect');raise PermissionError('Only loopback is allowed in isolated tests')
        return super().connect(address)
    def connect_ex(self,address):
        if self.family in (socket.AF_INET,socket.AF_INET6) and not local(address[0]):
            blocked.append('external_connect_ex');raise PermissionError('Only loopback is allowed in isolated tests')
        return super().connect_ex(address)
    def sendto(self,data,*args):
        address=args[-1]
        if self.family in (socket.AF_INET,socket.AF_INET6) and not local(address[0]):
            blocked.append('external_sendto');raise PermissionError('Only loopback is allowed in isolated tests')
        return super().sendto(data,*args)
def lookup(host,*args,**kwargs):
    try:ipaddress.ip_address(host.split('%',1)[0]);numeric=True
    except (ValueError,AttributeError):numeric=False
    if not local(host) and not numeric:blocked.append('external_dns');raise socket.gaierror('External DNS disabled in isolated tests')
    return original_lookup(host,*args,**kwargs)
socket.socket=IsolatedSocket;socket.getaddrinfo=lookup
original_popen=subprocess.Popen
class IsolatedProcess(original_popen):
    def __init__(self,args,*pargs,**kwargs):
        values=[str(value) for value in args] if isinstance(args,(list,tuple)) else [str(args)]
        name=Path(values[0]).name
        if name in ('codex','curl','wget','ssh','scp','arping') or name=='systemctl' and any(v in values for v in ('start','stop','restart','enable','disable','daemon-reload')) or name=='nft' and not any(v in values for v in ('list','--check')):
            blocked.append('mutating_subprocess:'+name);raise PermissionError('External/mutating command disabled in isolated tests')
        super().__init__(args,*pargs,**kwargs)
subprocess.Popen=IsolatedProcess
started=time.time()
print('AUDIT_DIRECTORY='+str(case),flush=True)
suite=unittest.defaultTestLoader.discover(str(case/'tests'),pattern='test_*.py')
suite.addTests(unittest.defaultTestLoader.loadTestsFromName('s3_offline_test'))
with (case/'test-output.log').open('w',buffering=1) as output:
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
summary={'directory':str(case),'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':[(test.id(),reason) for test,reason in result.skipped],'failed_tests':[test.id() for test,_ in result.failures+result.errors],'blocked_operations':blocked,'seconds':round(time.time()-started,2)}
(case/'test-summary.json').write_text(json.dumps(summary,indent=2))
print(json.dumps(summary),flush=True)
for test,trace in result.failures+result.errors:print('\n'+test.id()+'\n'+trace,flush=True)
sys.exit(not result.wasSuccessful())
