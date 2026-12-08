"""Bounded, payload-free per-speaker network diagnostics."""
from collections import deque
import threading
import time

class NetworkTrace:
    def __init__(self, limit=64):
        self.events=deque(maxlen=limit)
        self.lock=threading.Lock()

    def add(self, kind, **metadata):
        allowed={'dns':{'name','qtype','destination'},'tcp':{'destination','source_port','destination_port','flags'}}
        if kind not in allowed or set(metadata)-allowed[kind]:
            raise ValueError('Only connection metadata may be traced')
        with self.lock:
            self.events.append({'at':time.time(),'kind':kind,**metadata})

    def snapshot(self):
        with self.lock:return list(self.events)
