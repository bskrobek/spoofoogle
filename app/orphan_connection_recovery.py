"""Recover dropped pre-interception HTTPS sessions without touching live ones.

No payload is read or retained. The caller must enforce device/IP/MAC scope and
WAN isolation, and provide live accepted connection state. A TCP reset merely
ends an obsolete TCP session; authentication and TLS still happen normally.
"""
from collections import OrderedDict, deque
import time

class OrphanConnectionRecovery:
    def __init__(self, clock=time.monotonic, grace=5, retry_delay=2, cooldown=30, limit=128):
        self.clock=clock;self.grace=grace;self.retry_delay=retry_delay
        self.cooldown=cooldown;self.limit=limit
        self.flows=OrderedDict();self.sent=deque()

    def inspect(self, destination, source_port, flags, active=False):
        now=self.clock();key=(destination,source_port)
        while self.flows and next(iter(self.flows.values()))['updated']<now-180:
            self.flows.popitem(last=False)
        while self.sent and self.sent[0]<=now-60:self.sent.popleft()
        if active or flags & (1|4):
            self.flows.pop(key,None);return False
        if flags & 2:
            self.flows[key]={'updated':now,'wait_until':now+self.grace,'first_ack':None,'last_reset':None}
            self.flows.move_to_end(key)
        elif flags & 16:
            item=self.flows.get(key)
            if item is None:
                item={'updated':now,'wait_until':now,'first_ack':now,'last_reset':None}
                self.flows[key]=item
            item['updated']=now;self.flows.move_to_end(key)
            if item['first_ack'] is None:item['first_ack']=now
            if (now>=item['wait_until'] and now-item['first_ack']>=self.retry_delay
                    and (item['last_reset'] is None or now-item['last_reset']>=self.cooldown)
                    and len(self.sent)<8):
                item['last_reset']=now;self.sent.append(now)
                return True
        while len(self.flows)>self.limit:self.flows.popitem(last=False)
        return False

def stale_connection_reset(packet, pc_mac, mini_ip, mini_mac, local_ip, recovery, is_active):
    from scapy.all import Ether, IP, TCP
    from probe_forwarder import is_wan_ipv4
    if not all(packet.haslayer(layer) for layer in (Ether,IP,TCP)):return None
    if (packet[Ether].src.lower()!=mini_mac.lower() or packet[Ether].dst.lower()!=pc_mac.lower()
            or packet[IP].src!=mini_ip or packet[IP].dst==local_ip
            or packet[IP].frag or int(packet[IP].flags)&1
            or packet[TCP].dport!=443 or not is_wan_ipv4(packet[IP].dst)):return None
    if not recovery.inspect(packet[IP].dst,int(packet[TCP].sport),int(packet[TCP].flags),
                            active=is_active(int(packet[TCP].sport))):return None
    return (Ether(src=pc_mac,dst=mini_mac)/IP(src=packet[IP].dst,dst=mini_ip)/
            TCP(sport=443,dport=int(packet[TCP].sport),flags='R',seq=int(packet[TCP].ack)))
