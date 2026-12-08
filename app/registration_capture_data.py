"""Private, owner-local registration response storage. No network operations.

Validation checks known protobuf shape only, not signatures or device acceptance.
"""
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import zlib

from s3_offline import fields

MAX_BYTES = 4 * 1024 * 1024
BODY_NAME = 'registration_response.body.bin'
META_NAME = 'registration_response.metadata.json'
CONTENT_TYPES = {'application/protobuf', 'application/x-protobuf', 'application/octet-stream'}


@dataclass
class Response:
    body: bytes = field(repr=False)
    headers: list = field(default_factory=list)
    status: int = 200
    trailers: list = field(default_factory=list)
    route_id: str = 'owned_registration_capture'
    request_method: str = 'POST'


def validate_response(body: bytes, content_encoding=''):
    """Return value-free metadata; raise a payload-free ValueError on failure."""
    try:
        if not isinstance(body, bytes) or not body or len(body) > MAX_BYTES:
            raise ValueError()
        encoding = content_encoding.strip().lower()
        if encoding in ('', 'identity'):
            decoded = body
        elif encoding == 'gzip':
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
            decoded = decoder.decompress(body, MAX_BYTES + 1)
            if (len(decoded) > MAX_BYTES or decoder.unconsumed_tail or
                    not decoder.eof or decoder.unused_data):
                raise ValueError()
        else:
            raise ValueError()
        outer = fields(decoded)
        configs = [v for n, w, v in outer if n == 1 and w == 2]
        if len(configs) != 1 or any(n == 1 and w != 2 for n, w, _ in outer):
            raise ValueError()
        config = fields(configs[0])
        identifiers = [v for n, w, v in config if n == 1 and w == 2]
        if (len(identifiers) != 1 or not 0 < len(identifiers[0]) <= 1024 or
                any(n == 1 and w != 2 for n, w, _ in config)):
            raise ValueError()
        return {
            'body_length': len(body), 'decoded_length': len(decoded),
            'sha256': hashlib.sha256(body).hexdigest(),
            'outer_field_count': len(outer), 'config_field_count': len(config),
            'known_shape_valid': True,
        }
    except Exception:
        raise ValueError('invalid registration response shape or encoding') from None


def _safe_headers(headers):
    pairs = headers.items() if hasattr(headers, 'items') else headers
    safe = {}
    for name, value in pairs:
        if isinstance(name, bytes):
            name = name.decode('ascii')
        name = name.lower()
        if name not in ('content-type', 'content-encoding', ':status', 'status'):
            continue
        if isinstance(value, bytes):
            value = value.decode('ascii')
        if not isinstance(value, str) or '\r' in value or '\n' in value:
            raise ValueError('invalid registration response headers')
        if name in safe:
            raise ValueError('duplicate registration response headers')
        safe[name] = value.strip().lower()
    if any(safe.get(k, '200') != '200' for k in (':status', 'status')):
        raise ValueError('registration response was not successful')
    content_type = safe.get('content-type', '').split(';', 1)[0].strip()
    encoding = safe.get('content-encoding', '')
    if content_type not in CONTENT_TYPES or encoding not in ('', 'identity', 'gzip'):
        raise ValueError('unsupported registration response headers')
    return content_type, encoding


def _atomic(path, payload):
    fd, temporary = tempfile.mkstemp(prefix='.registration_', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        deadline = time.monotonic() + 1.0
        while True:
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def save_response(root, body, headers):
    content_type, encoding = _safe_headers(headers)
    metadata = validate_response(body, encoding)
    metadata.update(content_type=content_type, content_encoding=encoding,
                    status=200, scope='private_owned_mini_registration',
                    validation='known_protobuf_shape_only')
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    _atomic(root / BODY_NAME, body)
    if hashlib.sha256((root / BODY_NAME).read_bytes()).hexdigest() != metadata['sha256']:
        raise ValueError('registration storage verification failed')
    _atomic(root / META_NAME, json.dumps(metadata, indent=2).encode('utf-8'))
    return metadata


def load_response(root):
    root = Path(root)
    try:
        meta_path, body_path = root / META_NAME, root / BODY_NAME
        if meta_path.stat().st_size > 8192 or body_path.stat().st_size > MAX_BYTES:
            raise ValueError()
        metadata = json.loads(meta_path.read_text(encoding='utf-8'))
        content_type, encoding = _safe_headers([
            ('content-type', metadata['content_type']),
            ('content-encoding', metadata['content_encoding']),
            (':status', str(metadata['status']))])
        body = body_path.read_bytes()
        actual = validate_response(body, encoding)
        if any(metadata.get(k) != v for k, v in actual.items()):
            raise ValueError()
        headers = [('content-type', content_type)]
        if encoding:
            headers.append(('content-encoding', encoding))
        return Response(body=body, headers=headers)
    except Exception:
        raise ValueError('registration capture missing or invalid') from None
