"""Local setup state and cross-process serialization; no network actions."""
from contextlib import contextmanager
import os,threading
from pathlib import Path
from panel_data import atomic_json,read_json
_lock=threading.RLock()

@contextmanager
def locked(root):
    path=Path(root).parent/'runtime/speaker_setup';path.mkdir(parents=True,exist_ok=True)
    with _lock,open(path/'setup.lock','a+b') as handle:
        if os.name!='nt':
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX)
        try:yield path
        finally:
            if os.name!='nt':fcntl.flock(handle,fcntl.LOCK_UN)
