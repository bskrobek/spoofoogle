"""Linux-only scoped Mini interception. --check is read-only and never changes ARP."""
import argparse,hashlib,ipaddress,json,os,re,shlex,shutil,signal,subprocess,sys,time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
TABLE='mini_asystent'
LOCAL_V4=('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','169.254.0.0/16','127.0.0.0/8','224.0.0.0/4','255.255.255.255')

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

def _iptables_bin():
    for candidate in ('/usr/sbin/iptables-legacy','/sbin/iptables-legacy','/usr/sbin/iptables','/sbin/iptables'):
        if Path(candidate).is_file():return candidate
    return shutil.which('iptables-legacy') or shutil.which('iptables') or '/usr/sbin/iptables'

def iptables(arguments,check=True):
    env=os.environ.copy()
    if hasattr(os,'geteuid') and os.geteuid()!=0 and 'XTABLES_LOCKFILE' not in env:
        lock=ROOT.parent/'runtime/xtables.lock'
        lock.parent.mkdir(parents=True,exist_ok=True)
        env['XTABLES_LOCKFILE']=str(lock)
    return subprocess.run([_iptables_bin(),'-w','5',*arguments],text=True,capture_output=True,check=check,env=env)

def nft_supported():
    try:return nft(['list','tables'],check=False).returncode==0
    except OSError:return False

def _iptables_chains(table):
    digest=hashlib.sha256(str(table).encode()).hexdigest()[:12]
    return 'MN_'+digest,'MF_'+digest

def _delete_jumps(ipt_table,parent,chain):
    try:listed=iptables(['-t',ipt_table,'-S',parent],check=False)
    except OSError:return
    if listed.returncode!=0:return
    for line in listed.stdout.splitlines():
        parts=shlex.split(line)
        if len(parts)>=4 and parts[0]=='-A' and parts[1]==parent and '-j' in parts:
            idx=parts.index('-j')
            if idx+1<len(parts) and parts[idx+1]==chain:
                iptables(['-t',ipt_table,'-D',parent,*parts[2:]],check=False)

def remove_iptables(table):
    nat_chain,fwd_chain=_iptables_chains(table)
    for ipt_table,parent,chain in (('nat','PREROUTING',nat_chain),('filter','FORWARD',fwd_chain)):
        _delete_jumps(ipt_table,parent,chain)
        try:
            iptables(['-t',ipt_table,'-F',chain],check=False)
            iptables(['-t',ipt_table,'-X',chain],check=False)
        except OSError:
            return

def install_iptables(table,iface,mini_ip,host_ip,tls_port,http_port):
    nat_chain,fwd_chain=_iptables_chains(table)
    remove_iptables(table)
    try:
        iptables(['-t','nat','-N',nat_chain])
        if host_ip:
            iptables(['-t','nat','-A',nat_chain,'-d',host_ip,'-p','tcp','--dport','443','-j','REDIRECT','--to-ports',str(tls_port)])
            iptables(['-t','nat','-A',nat_chain,'-d',host_ip,'-p','tcp','--dport','80','-j','REDIRECT','--to-ports',str(http_port)])
        for cidr in LOCAL_V4:
            iptables(['-t','nat','-A',nat_chain,'-d',cidr,'-j','RETURN'])
        iptables(['-t','nat','-A',nat_chain,'-p','tcp','--dport','443','-j','REDIRECT','--to-ports',str(tls_port)])
        iptables(['-t','nat','-A',nat_chain,'-p','tcp','--dport','80','-j','REDIRECT','--to-ports',str(http_port)])
        iptables(['-t','nat','-I','PREROUTING','1','-i',iface,'-s',mini_ip,'-j',nat_chain])

        iptables(['-t','filter','-N',fwd_chain])
        for cidr in LOCAL_V4:
            iptables(['-t','filter','-A',fwd_chain,'-d',cidr,'-j','RETURN'])
        iptables(['-t','filter','-A',fwd_chain,'-j','DROP'])
        iptables(['-t','filter','-I','FORWARD','1','-i',iface,'-s',mini_ip,'-j',fwd_chain])
    except Exception:
        remove_iptables(table)
        raise

def status_iptables(table):
    nat_chain,fwd_chain=_iptables_chains(table)
    summary=[];present=True
    for ipt_table,label,chain in (('nat','prerouting',nat_chain),('filter','forward',fwd_chain)):
        try:res=iptables(['-t',ipt_table,'-L',chain,'-v','-n','-x'],check=False)
        except OSError:return False,[]
        if res.returncode!=0:present=False;continue
        for line in res.stdout.splitlines()[2:]:
            bits=line.split()
            if len(bits)>=3 and bits[0].isdigit() and bits[2] in ('REDIRECT','DROP'):
                summary.append({'chain':label,'packets':int(bits[0])})
    return present,summary

def remove_rules():
    try:
        if nft(['list','table','inet',TABLE],check=False).returncode==0:
            nft(['delete','table','inet',TABLE])
    except OSError:
        pass
    remove_iptables(TABLE)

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
    use_nft=nft_supported()
    if use_nft:
        nft(['--check','--file','-'],input=rules(c))
    try:
        if use_nft:nft(['--file','-'],input=rules(c))
        else:install_iptables(TABLE,c['interface'],c['mini_ip'],None,443,80)
        sys.argv=[str(ROOT/'probe_forwarder.py'),'--server-pid',str(pid),'--seconds','0',
            '--block-wan','--local-connectivity','--local-ntp','--observe-bootstrap',
            '--stats-json',str(ROOT/'wan_stats.json')]
        forwarder.main()
    finally:remove_rules()

if __name__=='__main__':main()
