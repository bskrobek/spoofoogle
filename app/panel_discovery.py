"""Bounded mDNS discovery and read-only version metadata; no pairing or changes."""
import ipaddress,json,socket,threading,time
from pathlib import Path
from panel_data import ROOT,atomic_json
_LOCK=threading.Lock()
_LAST=0

def scan(root=ROOT,duration=4):
    global _LAST
    from network_environment import load
    network=load(root);subnet=ipaddress.ip_network(network['subnet'])
    if not _LOCK.acquire(blocking=False):raise ValueError('Skanowanie już trwa.')
    browser=zeroconf=None
    try:
        if time.monotonic()-_LAST<15 and _LAST:raise ValueError('Odczekaj 15 sekund przed kolejnym skanowaniem.')
        from zeroconf import Zeroconf,ServiceBrowser,ServiceListener,IPVersion
        found={};lock=threading.Lock()
        class Listener(ServiceListener):
            def add_service(self,zc,kind,name):self.update_service(zc,kind,name)
            def remove_service(self,zc,kind,name):pass
            def update_service(self,zc,kind,name):
                info=zc.get_service_info(kind,name,timeout=1000)
                if info is None:return
                props={k.decode('utf-8','replace'):v.decode('utf-8','replace') if isinstance(v,bytes) else str(v)
                    for k,v in info.properties.items()}
                model=props.get('md','')[:100]
                if 'mini' not in model.casefold() or not any(x in model.casefold() for x in ('google','nest')):return
                ips=[str(ipaddress.IPv4Address(a)) for a in info.addresses if len(a)==4]
                ips=[ip for ip in ips if ipaddress.ip_address(ip) in subnet]
                if not ips:return
                item={'id':props.get('id',name)[:150],'name':props.get('fn',name)[:100],
                    'model':model,'ip':ips[0],'port':info.port,'discovered_at':time.time()}
                with lock:
                    if len(found)<64:found[item['id']]=item
        zeroconf=Zeroconf(interfaces=[network['local_ip']],ip_version=IPVersion.V4Only)
        browser=ServiceBrowser(zeroconf,'_googlecast._tcp.local.',Listener())
        time.sleep(max(1,min(6,duration)))
        with lock:items=list(found.values())
        from speaker_firmware import enrich
        enrich(items)
        _LAST=time.monotonic()
        atomic_json(Path(root)/'panel_devices.json',{'scanned_at':time.time(),'devices':items})
        return len(items)
    finally:
        if browser is not None:browser.cancel()
        if zeroconf is not None:zeroconf.close()
        _LOCK.release()
