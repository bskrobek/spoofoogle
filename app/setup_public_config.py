"""One fixed, unauthenticated public bootstrap download; never a proxy."""
from pathlib import Path
import os,tempfile,time,urllib.request
from public_baseconfig import URL,MAX_BYTES,load,prepare_local_s3
from registration_capture_server import NoRedirect
from setup_store import locked

def ready(root):
    try:load(Path(root)/'public_baseconfig.body.bin');return True
    except (OSError,ValueError,KeyError):return False

def ensure(root,allow_google):
    root=Path(root)
    if ready(root):return {'ready':True,'downloaded':False}
    if not allow_google:return {'ready':False,'downloaded':False}
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    request=urllib.request.Request(URL,headers={'Accept':'application/json','Accept-Encoding':'identity'})
    with opener.open(request,timeout=10) as response:
        if response.status!=200:raise ValueError('Public configuration download failed')
        deadline=time.monotonic()+10;parts=[];length=0
        while True:
            if time.monotonic()>=deadline:raise TimeoutError('Public configuration download deadline')
            chunk=response.read1(min(65536,MAX_BYTES+1-length))
            if not chunk:break
            length+=len(chunk)
            if length>MAX_BYTES:raise ValueError('Public configuration exceeds limit')
            parts.append(chunk)
        body=b''.join(parts)
    with locked(root):
        if ready(root):return {'ready':True,'downloaded':False}
        descriptor,name=tempfile.mkstemp(prefix='.public_bootstrap_',dir=root)
        try:
            with os.fdopen(descriptor,'wb') as output:output.write(body)
            prepare_local_s3(Path(name),root/'public_baseconfig.body.bin')
        finally:Path(name).unlink(missing_ok=True)
    return {'ready':True,'downloaded':True}
