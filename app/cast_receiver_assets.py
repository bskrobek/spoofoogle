"""Verified static receiver cache only. No outbound requests or dynamic proxy."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit


class CastAssets:
    def __init__(self,directory):
        directory=Path(directory).resolve()
        self.directory=directory
        self.stamp=(directory/'manifest.json').stat().st_mtime_ns
        manifest=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
        assets=manifest['assets']
        if not 0<len(assets)<=50: raise ValueError('Invalid Cast asset manifest')
        self.assets={}
        total=0
        for path,metadata in assets.items():
            source=urlsplit(metadata['source'])
            if source.scheme!='https' or source.hostname!='www.gstatic.com' or source.path!=urlsplit(path).path:
                raise ValueError('Unexpected receiver asset source')
            filename=metadata['file']
            if not re.fullmatch(r'[0-9a-f]{64}\.bin',filename): raise ValueError('Unsafe receiver asset filename')
            with (directory/filename).open('rb') as file:
                body=file.read(4_000_001)
            if len(body)>4_000_000 or len(body)!=metadata['length'] or hashlib.sha256(body).hexdigest()!=metadata['sha256']:
                raise ValueError('Receiver asset integrity failure')
            kind=metadata['content_type']
            if any(c in kind for c in '\r\n\0'): raise ValueError('Invalid receiver content type')
            self.assets[source.path]=(body,kind)
            total+=len(body)
        if total>24_000_000: raise ValueError('Receiver cache too large')

    def match(self,path):
        if (self.directory/'manifest.json').stat().st_mtime_ns!=self.stamp:
            fresh=CastAssets(self.directory)
            self.assets=fresh.assets
            self.stamp=fresh.stamp
        return self.assets.get(urlsplit(path).path)
