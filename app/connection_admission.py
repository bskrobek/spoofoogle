"""Bounded independent capacity for handshakes, voice and bootstrap traffic."""
import threading
from speaker_transport_profiles import BOOTSTRAP_HOSTS

class ConnectionAdmission:
    def __init__(self):
        self.limits={'handshake':8,'voice':4,'bootstrap':2*len(BOOTSTRAP_HOSTS),'connectivity':2}
        self.used={key:0 for key in self.limits}
        self.host_used={host:0 for host in BOOTSTRAP_HOSTS}
        self.lock=threading.Lock()

    def acquire(self,kind,host=None):
        with self.lock:
            if kind=='bootstrap':
                if host not in self.host_used:raise ValueError('Unknown bootstrap host')
                if self.host_used[host]>=2:return None
            if self.used[kind]>=self.limits[kind]:return None
            self.used[kind]+=1
            if kind=='bootstrap':self.host_used[host]+=1
            return Lease(self,kind,host)

    def snapshot(self):
        with self.lock:return {**self.used,'bootstrap_by_host':dict(self.host_used)}

class Lease:
    def __init__(self,owner,kind,host=None):self.owner=owner;self.kind=kind;self.host=host;self.released=False
    def release(self):
        with self.owner.lock:
            if not self.released:
                self.owner.used[self.kind]-=1
                if self.kind=='bootstrap':self.owner.host_used[self.host]-=1
                self.released=True
