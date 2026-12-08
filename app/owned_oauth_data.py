"""Private owned-device OAuth reply cache. Never displays token values."""
import hashlib
import json
from pathlib import Path
import os
import tempfile
from registration_capture_data import Response
from registration_capture_client import validate_baseconfig

NAME='owned_oauth'


def save(root,body,headers):
    kind=headers.get('content-type','')
    encoding=headers.get('content-encoding','')
    if any(c in kind+encoding for c in '\r\n'):
        raise ValueError('Invalid OAuth response metadata')
    validate_baseconfig(body,encoding,kind)
    metadata={'sha256':hashlib.sha256(body).hexdigest(),'body_length':len(body),
              'content_type':kind,'content_encoding':encoding,'status':200,
              'scope':'private_owned_mini_oauth'}
    root=Path(root)
    for suffix,data in (('.body.bin',body),('.metadata.json',json.dumps(metadata).encode())):
        descriptor,pending=tempfile.mkstemp(prefix='.owned_oauth_',dir=root)
        try:
            with os.fdopen(descriptor,'wb') as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(pending,root/(NAME+suffix))
        finally:
            if os.path.exists(pending): os.unlink(pending)


def load(root):
    root=Path(root)
    metadata=json.loads((root/(NAME+'.metadata.json')).read_text())
    with (root/(NAME+'.body.bin')).open('rb') as source:
        body=source.read(4_000_001)
    if (metadata.get('scope')!='private_owned_mini_oauth' or metadata.get('status')!=200
            or metadata.get('body_length')!=len(body)
            or metadata.get('sha256')!=hashlib.sha256(body).hexdigest()):
        raise ValueError('OAuth reply integrity failure')
    kind,encoding=metadata['content_type'],metadata['content_encoding']
    if any(c in kind+encoding for c in '\r\n'):
        raise ValueError('Invalid OAuth response metadata')
    validate_baseconfig(body,encoding,kind)
    headers=[('content-type',kind)]
    if encoding: headers.append(('content-encoding',encoding))
    return Response(body=body,headers=headers,route_id='owned_oauth_capture')
