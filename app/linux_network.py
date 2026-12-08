"""Linux-only scoped Mini interception. --check is read-only and never changes ARP."""
import argparse,ipaddress,json,os,re,signal,subprocess,sys,time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
TABLE='mini_asystent'

def validate(config):
    from network_environment import normalize
    return normalize(config)


def rules(config):
    c=validate(config);iface=c['interface'];mini=c['mini_ip']
    return f'''table inet {TABLE} {{
 set local_v4 {{ type ipv4_addr; flags interval; elements = {{ 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16, 127.0.0.0/8, 224.0.0.0/4, 255.255.255.255 }} }}
 chain prerouting {{ type nat hook prerouting priority dstnat; policy accept;
  iifname "{iface}" ip saddr {mini} ip daddr != @local_v4 tcp dport {{ 80, 443 }} counter redirect
 }}
 chain forward {{ type filter hook forward priority -10; policy accept;
  iifname "{iface}" ip saddr {mini} ip daddr != @local_v4 counter drop
 }}
}}
'''

def nft(arguments,input=None,check=True):
    return subprocess.run(['/usr/sbin/nft',*arguments],input=input,text=True,capture_output=True,check=check)

def remove_rules():
    if nft(['list','table','inet',TABLE],check=False).returncode==0:
        nft(['delete','table','inet',TABLE])

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--run',action='store_true')
    args=parser.parse_args()
    if os.name=='nt': raise RuntimeError('Linux required')
    from network_environment import legacy_enabled
    if args.run and not legacy_enabled(ROOT):return
    from network_environment import load
    c=load(ROOT,require_legacy=True)
    addresses=json.loads(subprocess.check_output(['ip','-j','-4','addr','show',c['interface']],text=True))
    if not any(a.get('local')==c['local_ip'] for entry in addresses for a in entry['addr_info']):
        raise RuntimeError('Configured IP not present on interface')
    if not args.run:
        print(json.dumps({'configuration_valid':True,'network_changed':False,'mini_ipv6_isolation_verified':False}))
        return
    deadline=time.monotonic()+90
    while True:
        try:
            ready=json.loads((ROOT/'offline_ready.json').read_text())
            pid=int(ready['pid'])
            command=Path(f'/proc/{pid}/cmdline').read_bytes()
            if b'offline_bot.py' in command and ready['port']==443 and ready['mode']=='native': break
        except (OSError,ValueError,KeyError):pass
        if time.monotonic()>deadline: raise RuntimeError('Voice listener not ready; ARP unchanged')
        time.sleep(.25)
    import probe_forwarder as forwarder
    from scapy.all import get_if_hwaddr,getmacbyip
    from network_environment import verify_router,verify_peer
    verify_peer(c,c['mini_ip'],c['mini_mac']);verify_router(c)
    forwarder.IFACE=c['interface'];forwarder.PC_IP=c['local_ip']
    forwarder.MINI_IP=c['mini_ip'];forwarder.MINI_MAC=c['mini_mac']
    forwarder.ROUTER_IP=c['router_ip'];forwarder.ROUTER_MAC=c['router_mac']
    def stop(signum,frame):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    remove_rules()
    nft(['--check','--file','-'],input=rules(c))
    try:
        nft(['--file','-'],input=rules(c))
        sys.argv=[str(ROOT/'probe_forwarder.py'),'--server-pid',str(pid),'--seconds','0',
            '--block-wan','--local-connectivity','--local-ntp','--observe-bootstrap',
            '--stats-json',str(ROOT/'wan_stats.json')]
        forwarder.main()
    finally:remove_rules()

if __name__=='__main__':main()
