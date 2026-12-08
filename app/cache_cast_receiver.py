"""Prefetch public Google receiver assets on PC; never proxy Mini requests."""
import hashlib
import html
import json
import os
from pathlib import Path
import re
import urllib.request
from urllib.parse import urljoin,urlsplit

ROOT=Path(__file__).parent/'cast_receiver_cache'
START='https://www.gstatic.com/cast/sdk/default_receiver/1.0/app.html'
PREFIXES=('/cast/','/eureka/player/','/chrome/android/castreceiver/')


def allowed(url):
    parts=urlsplit(url)
    return parts.scheme=='https' and parts.hostname=='www.gstatic.com' and parts.port in (None,443) and not parts.username and not parts.fragment and parts.path.startswith(PREFIXES)


def main():
    ROOT.mkdir(exist_ok=True)
    queue=[START,'https://www.gstatic.com/eureka/player/0000/skins/cast/skin.css',
           'https://www.gstatic.com/cast/sdk/libs/mediaplayer/1.0.0/media_player.js']
    visited=set()
    assets={}
    total=0
    while queue:
        url=queue.pop(0)
        if url in visited: continue
        if len(visited)>=50: raise ValueError('Receiver asset count exceeds bound')
        visited.add(url)
        if not allowed(url): continue
        with urllib.request.urlopen(urllib.request.Request(url,headers={'Accept-Encoding':'identity'}),timeout=15) as response:
            if response.status!=200 or not allowed(response.url): raise ValueError('Unsuccessful receiver asset')
            body=response.read(8_000_001)
            kind=response.headers.get('Content-Type','application/octet-stream')
        if not body or len(body)>8_000_000: raise ValueError('Invalid receiver asset size')
        total+=len(body)
        if total>24_000_000: raise ValueError('Receiver cache exceeds bound')
        digest=hashlib.sha256(body).hexdigest()
        destination=ROOT/(digest+'.bin')
        if not destination.exists():
            pending=ROOT/(digest+'.pending')
            pending.write_bytes(body)
            os.replace(pending,destination)
        key=urlsplit(url).path
        if urlsplit(url).query: key+='?'+urlsplit(url).query
        assets[key]={'file':digest+'.bin','sha256':digest,'length':len(body),'content_type':kind,'source':url}
        print(json.dumps({'path':key,'bytes':len(body)}),flush=True)
        if any(label in kind for label in ('html','javascript','css')):
            text=body.decode('utf-8',errors='replace')
            for value in re.findall(r'''["']([^"'\r\n]{1,512})["']''',text):
                if not re.fullmatch(r'(?:https:)?//[A-Za-z0-9.-]+/[A-Za-z0-9/_.%~+?=&-]+|[A-Za-z0-9/_.%~+-]+(?:\?[A-Za-z0-9_=&%.-]+)?',value):
                    continue
                target=urljoin(url,html.unescape(value))
                if allowed(target) and re.search(r'(?:^|/)[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:js|css|html|png|svg|woff2?)$',urlsplit(target).path):
                    if target not in visited: queue.append(target)
    pending=ROOT/'manifest.pending'
    pending.write_text(json.dumps({'assets':assets,'total_bytes':total},indent=2),encoding='utf-8')
    os.replace(pending,ROOT/'manifest.json')
    print(json.dumps({'cached_assets':len(assets),'total_bytes':total}),flush=True)


if __name__=='__main__': main()
