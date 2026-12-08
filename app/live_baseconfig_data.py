"""Private exact device baseconfig cache. No network; no request/header storage."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from registration_capture_client import validate_baseconfig
from registration_capture_data import Response

BODY='device_baseconfig.body.bin'
META='device_baseconfig.metadata.json'


def save(root,body,headers):
    root=Path(root)
    kind=headers.get('content-type','')
    encoding=headers.get('content-encoding','')
    if any(c in kind+encoding for c in '\r\n'):
        raise ValueError('Invalid configuration metadata')
    validate_baseconfig(body,encoding,kind)
    metadata={'sha256':hashlib.sha256(body).hexdigest(),'body_length':len(body),
              'content_type':kind,'content_encoding':encoding,'status':200,
              'scope':'private_owned_mini_baseconfig'}
    # Install metadata last. A partial write never becomes a verified fixture.
    for name,data in ((BODY,body),(META,json.dumps(metadata,indent=2).encode())):
        descriptor,pending=tempfile.mkstemp(prefix='.device_baseconfig_',dir=root)
        try:
            with os.fdopen(descriptor,'wb') as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(pending,root/name)
        finally:
            if os.path.exists(pending):
                os.unlink(pending)


def load(root):
    root=Path(root)
    metadata=json.loads((root/META).read_text(encoding='utf-8'))
    with (root/BODY).open('rb') as source:
        body=source.read(4_000_001)
    if (metadata.get('status')!=200 or metadata.get('scope')!='private_owned_mini_baseconfig'
            or metadata.get('body_length')!=len(body)
            or metadata.get('sha256')!=hashlib.sha256(body).hexdigest()):
        raise ValueError('Device configuration integrity failure')
    kind,encoding=metadata['content_type'],metadata['content_encoding']
    if any(c in kind+encoding for c in '\r\n'):
        raise ValueError('Invalid configuration metadata')
    validate_baseconfig(body,encoding,kind)
    headers=[('content-type',kind)]
    if encoding:
        headers.append(('content-encoding',encoding))
    return Response(body=body,headers=headers,route_id='owned_device_baseconfig',request_method='GET')
