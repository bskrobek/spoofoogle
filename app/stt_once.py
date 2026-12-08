"""A single approved, expiring diagnostic capture independent of live settings."""
import json,os,threading,time
from pathlib import Path
_lock=threading.Lock()

def capture(root,audio):
    directory=Path(root).parent/'runtime/stt_once'
    marker=directory/'request.json'
    if not marker.is_file():return
    with _lock:
        try:
            value=json.loads(marker.read_text())
            if value.get('state')!='waiting' or not time.time()<float(value['expires_at']):return
            if len(audio)>4*1024*1024:return
            marker.unlink()  # Claim once; no new capture while comparison runs.
            path=directory/'sample.part'
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'wb') as stream:stream.write(audio)
            os.replace(path,directory/'sample.flac')
        except (OSError,ValueError,TypeError,KeyError):return
