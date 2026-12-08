"""Local-only IPC for an explicitly armed, bounded registration capture.

This module never connects to Google. Existing captured responses take priority.
Headers/body are transient IPC input and are never logged or persisted here.
"""
import base64
import http.client
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
import zlib

HOST='clients3.google.com'
PATH='/cast/cloudcast/device/register'
BASECONFIG_PATH='/cast/chromecast/device/baseconfig'
OAUTH_PATH='/cast/orchestration/googleoauthtoken'
MAX_REPLY=4_000_000


def validate_baseconfig(raw,encoding='',content_type='application/json'):
    """Validate bounded live transport, not the public cached JSON schema.

    The owned device can negotiate another representation or a partial config.
    This response is transient and originates from the fixed TLS Google URL.
    Persisted public configuration still uses public_baseconfig.validate.
    """
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_REPLY:
        raise ValueError('Invalid public configuration size')
    kind=encoding.lower().strip()
    if kind in ('','identity'):
        decoded=raw
    elif kind=='gzip':
        decoder=zlib.decompressobj(16+zlib.MAX_WBITS)
        decoded=decoder.decompress(raw,MAX_REPLY+1)
        if len(decoded)>MAX_REPLY or decoder.unconsumed_tail or not decoder.eof or decoder.unused_data:
            raise ValueError('Invalid bounded bootstrap encoding')
    else:
        raise ValueError('Unsupported bootstrap encoding')
    mime=content_type.lower().split(';',1)[0].strip()
    if mime=='application/json':
        payload=decoded[4:] if decoded.startswith(b")]}'") else decoded
        try:
            document=json.loads(payload.decode('utf-8'))
        except (UnicodeError,RecursionError) as error:
            raise ValueError('Invalid public configuration encoding') from error
        if not isinstance(document,dict) or not document:
            raise ValueError('Refusing an empty application configuration')
    elif mime not in ('application/protobuf','application/x-protobuf','application/octet-stream'):
        raise ValueError('Unsupported live configuration content type')
    if not decoded:
        raise ValueError('Invalid public configuration size')
    return {'size_bytes':len(raw),'decoded_bytes':len(decoded)}


def eligible(host,method,path,kind):
    try:
        parts=urlsplit(path)
        common=(host==HOST and not parts.scheme and not parts.netloc and not parts.fragment)
        return common and ((method=='GET' and parts.path==BASECONFIG_PATH) or
                (method=='POST' and parts.path in (PATH,OAUTH_PATH) and
                 kind.lower().split(';',1)[0] in ('application/protobuf','application/x-protobuf')))
    except ValueError:
        return False


class RegistrationCapture:
    def __init__(self,root):
        self.root=Path(root)

    def reply(self,host,method,path,kind,body,headers):
        if not eligible(host,method,path,kind):
            return None
        from registration_capture_data import load_response
        oauth=urlsplit(path).path==OAUTH_PATH
        if oauth and (self.root/'owned_oauth.metadata.json').is_file():
            from owned_oauth_data import load
            return load(self.root)
        if method=='POST' and not oauth and (self.root/'registration_response.metadata.json').is_file():
            return load_response(self.root)
        info_path=self.root/'registration_capture_bridge.json'
        if not info_path.is_file():
            return None
        info=json.loads(info_path.read_text(encoding='utf-8'))
        if info.get('server_pid')!=os.getpid():
            return None
        port=info.get('port')
        if not isinstance(port,int) or not 1<=port<=65535:
            raise ValueError('Invalid local capture port')
        payload=json.dumps({'method':method,'path':path,'headers':list(headers),
            'body':base64.b64encode(body).decode('ascii')},ensure_ascii=True).encode()
        if len(payload)>200_000:
            raise ValueError('Capture IPC input exceeds limit')
        connection=http.client.HTTPConnection('127.0.0.1',port,timeout=12)
        try:
            connection.request('POST','/capture-register',body=payload,
                headers={'Content-Type':'application/json','X-Local-Capture-Token':info['token']})
            response=connection.getresponse()
            raw=response.read(MAX_REPLY+1)
            if len(raw)>MAX_REPLY:
                raise ValueError('Capture IPC reply exceeds limit')
            if response.status!=200:
                return None
            if method=='GET':
                from bootstrap_replay import Response
                encoding=response.getheader('Content-Encoding','')
                validate_baseconfig(raw,encoding,response.getheader('Content-Type',''))
                selected=[('content-type',response.getheader('Content-Type','application/json'))]
                if encoding:
                    selected.append(('content-encoding',encoding))
                return Response(status=200,body=raw,
                    headers=selected,
                    route_id='live_google_baseconfig',request_method='GET')
            # Only verified successful responses are installed by the helper.
            # Load its hash-checked file rather than trusting arbitrary IPC bytes.
            if oauth:
                from owned_oauth_data import load
                saved=load(self.root)
            else:
                saved=load_response(self.root)
            if saved.body!=raw:
                raise ValueError('Captured reply differs from saved response')
            return saved
        except (OSError,http.client.HTTPException):
            # The bounded helper exits when its window closes. Ordinary local
            # bootstrap must then continue using verified replay, not lose TLS.
            return None
        finally:
            connection.close()
