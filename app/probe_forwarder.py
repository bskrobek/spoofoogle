"""Time-limited Mini DNS redirect with L2 forwarding for other gateway traffic.

Unlike the old script, this relays ordinary IPv4 traffic and restores the real
router mapping on exit. It never changes Windows routing settings.
"""
import argparse
import ctypes
import ipaddress
import json
import logging
import os
import struct
import threading
import time
from pathlib import Path
from scapy.all import ARP, DNS, DNSRR, Ether, IP, TCP, UDP, AsyncSniffer, conf, get_if_hwaddr, sendp

try:
    _network=json.loads(Path(__file__).with_name('linux_network.json').read_text(encoding='utf-8-sig'))
except (OSError,ValueError):_network={}
MINI_IP,MINI_MAC=_network.get('mini_ip'),_network.get('mini_mac')
PC_IP,ROUTER_IP,ROUTER_MAC=_network.get('local_ip'),_network.get('router_ip'),_network.get('router_mac')
LOCAL_CONNECTION_ACTIVE=None
BEFORE_RESTORE=None
IFACE,DOMAIN=_network.get('interface'),'assistant-s3-pa.googleapis.com'
CONNECTIVITY_DOMAIN = 'connectivitycheck.gstatic.com'
LEGACY_CONNECTIVITY_DOMAINS = frozenset(('clients1.google.com',))
BOOTSTRAP_DOMAINS = frozenset(('www.googleapis.com', 'homeplatformmesh-pa.googleapis.com',
                              'lycraservice-pa.googleapis.com', 'gcm-http.googleapis.com',
                              'play.googleapis.com', 'android.clients.google.com',
                              'clients3.google.com', 'tools.google.com', 'www.gstatic.com'))
LAN_V4 = tuple(ipaddress.IPv4Network(value) for value in
               ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16',
                '169.254.0.0/16', '127.0.0.0/8', '224.0.0.0/4'))


def is_wan_ipv4(destination):
    """Keep private/local/broadcast traffic; deny other IPv4 gateway traffic.

    Explicit ranges avoid treating documentation/reserved WAN destinations as
    LAN merely because ipaddress.is_private includes special-purpose addresses.
    This policy does not inspect, intercept, or block IPv6.
    """
    address = ipaddress.IPv4Address(destination)
    return address != ipaddress.IPv4Address('255.255.255.255') and not any(
        address in network for network in LAN_V4)


NTP_EPOCH = 2208988800


def ntp_timestamp(unix_time):
    whole = int(unix_time)
    return struct.pack('!II', (whole + NTP_EPOCH) & 0xffffffff,
                       int((unix_time - whole) * 2**32))


def local_ntp_payload(request, now):
    """Return a 48-byte SNTP response, or None for unsupported requests."""
    if len(request) < 48:
        return None
    version, mode = (request[0] >> 3) & 7, request[0] & 7
    if version not in (3, 4) or mode != 3:
        return None
    response = bytearray(48)
    response[:4] = bytes(((version << 3) | 4, 2, request[2], 236))  # LI0, server, stratum2, precision -20
    response[4:12] = struct.pack('!II', 655, 655)  # root delay/dispersion about 10 ms
    response[12:16] = ipaddress.IPv4Address(PC_IP).packed
    response[16:24] = ntp_timestamp(now - 1)
    response[24:32] = request[40:48]  # exact request transmit -> originate echo
    response[32:40] = response[40:48] = ntp_timestamp(now)
    return bytes(response)


def route_packet(packet, pc_mac, block_wan=False, counters=None, local_connectivity=False,
                 local_ntp=False, ntp_clock=None, observe_bootstrap=False,capture_registration=False):
    if not (packet.haslayer(Ether) and packet.haslayer(IP)):
        return None
    if packet[Ether].src.lower() != MINI_MAC or packet[Ether].dst.lower() != pc_mac.lower():
        return None
    if packet[IP].src != MINI_IP or packet[IP].dst == PC_IP:
        return None
    if block_wan and local_ntp and packet.haslayer(UDP) and packet[UDP].dport == 123:
        request = bytes(packet[UDP].payload)
        now = (ntp_clock or time.time)()
        response = local_ntp_payload(request, now)
        if response is not None:
            if counters is not None:
                counters['ntp_local'] = counters.get('ntp_local', 0) + 1
            client_tx = None
            if request[40:48] != bytes(8):
                seconds, fraction = struct.unpack('!II', request[40:48])
                candidate = seconds - NTP_EPOCH + fraction / 2**32
                if 946684800 <= candidate <= 4102444800:
                    client_tx = candidate
            logging.info('Local NTP reply original_dst=%s pc_time=%.6f client_tx_unix=%s offset_seconds=%s',
                         packet[IP].dst, now, client_tx,
                         None if client_tx is None else round(now - client_tx, 6))
            return (Ether(src=pc_mac, dst=MINI_MAC) / IP(src=packet[IP].dst, dst=MINI_IP) /
                    UDP(sport=123, dport=packet[UDP].sport) / response)
    if packet.haslayer(UDP) and packet[UDP].dport == 53 and packet.haslayer(DNS):
        dns = packet[DNS]
        question = dns.qd[0] if dns.qd else None
        domains = (DOMAIN, CONNECTIVITY_DOMAIN, *LEGACY_CONNECTIVITY_DOMAINS) if local_connectivity else (DOMAIN,)
        if observe_bootstrap:
            domains = (*domains, *BOOTSTRAP_DOMAINS)
        if capture_registration:
            domains=(*domains,'clients3.google.com')
        name = question.qname.decode(errors='replace').rstrip('.').lower() if question else ''
        eligible_type = name not in LEGACY_CONNECTIVITY_DOMAINS or question.qtype in (1, 28)
        if dns.qr == 0 and question and name in domains and eligible_type:
            response = DNS(id=dns.id, qr=1, rd=dns.rd, ra=1, qd=dns.qd, ancount=0)
            if question.qtype == 1:
                response.an = DNSRR(rrname=question.qname, type='A', ttl=10, rdata=PC_IP)
                response.ancount = 1
            return (Ether(src=pc_mac, dst=MINI_MAC) / IP(src=packet[IP].dst, dst=MINI_IP) /
                    UDP(sport=53, dport=packet[UDP].sport) / response)
    if block_wan and is_wan_ipv4(packet[IP].dst):
        if counters is not None:
            counters['dropped_ipv4_wan'] = counters.get('dropped_ipv4_wan', 0) + 1
        return None
    # The original IP/TCP/UDP headers and checksums are preserved.
    return Ether(src=pc_mac, dst=ROUTER_MAC) / packet[IP].copy()


def write_stats_json(path,state):
    pending=path.with_suffix(path.suffix+'.tmp')
    try:
        pending.write_text(json.dumps(state,indent=2),encoding='utf-8')
        pending.replace(path)
        return True
    except OSError as error:
        # Readers can briefly deny atomic rename on Windows. This must never
        # stop forwarding or the independent monotonic WAN blocking policy.
        logging.warning('Stats update deferred; error_type=%s',type(error).__name__)
        return False


def process_alive(pid):
    if os.name != 'nt':
        if pid <= 0: return False
        try:
            os.kill(pid,0)
            return True
        except (ProcessLookupError,PermissionError): return False
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_uint32()
        return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
    finally:
        kernel.CloseHandle(handle)


def route_bootstrap_packet(packet, pc_mac, window, google_prefixes, *, counters=None,
                           local_connectivity=True, local_ntp=True, observe_bootstrap=True,
                           capture_registration=False):
    """One bounded, explicitly authorized exception; default remains BlockWan."""
    active = window.snapshot()['bootstrap_window_active']
    if active and packet.haslayer(IP) and is_wan_ipv4(packet[IP].dst):
        allowed_port = ((packet.haslayer(TCP) and packet[TCP].dport in (80,443,5228,5229,5230))
                        or (packet.haslayer(UDP) and packet[UDP].dport in (53,123)))
        if (not google_prefixes.allows(packet[IP].dst) or not allowed_port
                or packet[IP].frag or int(packet[IP].flags)&1):
            if counters is not None:
                counters['bootstrap_scope_dropped'] = counters.get('bootstrap_scope_dropped',0)+1
            return None
    result = route_packet(packet, pc_mac, block_wan=not active, counters=counters,
        local_connectivity=local_connectivity, local_ntp=local_ntp and not active,
        observe_bootstrap=observe_bootstrap and not active,capture_registration=capture_registration and active)
    if (active and result is not None and result.haslayer(IP)
            and result[IP].src==MINI_IP and is_wan_ipv4(result[IP].dst)):
        if counters is not None:
            counters['bootstrap_google_relayed'] = counters.get('bootstrap_google_relayed',0)+1
    return result


def main():
    if not all((MINI_IP,MINI_MAC,PC_IP,ROUTER_IP,ROUTER_MAC,IFACE)):raise ValueError('Explicit network and speaker profile required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server-pid', required=True, type=int)
    parser.add_argument('--seconds', type=int, default=180, choices=[0, *range(10, 301)], help='0 = bez limitu czasu')
    parser.add_argument('--block-wan', action='store_true',
                        help='Drop forwarded Mini WAN IPv4 only; IPv6 requires a router rule')
    parser.add_argument('--stats-json', type=Path,
                        help='Optional counters/status file; explicitly reports IPv4-only scope')
    parser.add_argument('--local-connectivity', action='store_true',
                        help='Redirect gstatic and clients1 connectivity DNS to the local PC')
    parser.add_argument('--local-ntp', action='store_true',
                        help='Answer owned Mini SNTP requests from PC time; requires --block-wan')
    parser.add_argument('--observe-bootstrap', action='store_true',
                        help='Redirect known Google API bootstrap hosts to a local diagnostic observer')
    parser.add_argument('--bootstrap-window-seconds',type=int,choices=range(0,151),default=0,
                        help='Explicit one-time Google bootstrap exception, armed until Mini cold-boot DNS; max150s')
    parser.add_argument('--capture-registration',action='store_true')
    args = parser.parse_args()
    if args.local_ntp and not args.block_wan:
        parser.error('--local-ntp requires --block-wan')
    if args.bootstrap_window_seconds and not args.block_wan:
        parser.error('--bootstrap-window-seconds requires automatic BlockWan restoration')
    if args.capture_registration and not args.bootstrap_window_seconds:
        parser.error('--capture-registration requires explicit bounded Google bootstrap window')
    window = None
    google_prefixes = None
    if args.bootstrap_window_seconds:
        from bootstrap_window import BootstrapWindow, GooglePrefixes
        window = BootstrapWindow(args.bootstrap_window_seconds)
        google_prefixes = GooglePrefixes(Path(__file__).with_name('bootstrap_google_prefixes.json'))
    from privacy import log_handler
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s',
                        handlers=[log_handler(Path(__file__).parent,'network.log')])
    pc_mac = get_if_hwaddr(IFACE).lower()
    lock = threading.Lock()
    counts = {'relayed': 0, 'dns': 0, 'dropped_ipv4_wan': 0,
              'dns_queries': 0, 'dns_query_repeats': 0, 'dns_observation_overflow': 0,
              'tcp_observation_overflow': 0, 'ntp_observation_overflow': 0, 'ntp_local': 0}
    observed_dns, observed_tls = set(), set()
    from network_trace import NetworkTrace
    trace=NetworkTrace()
    from orphan_connection_recovery import OrphanConnectionRecovery,stale_connection_reset
    recovery=OrphanConnectionRecovery() if os.name!='nt' and LOCAL_CONNECTION_ACTIVE is not None and args.block_wan else None
    def write_stats(running):
        if args.stats_json:
            window_state = window.snapshot() if window else {}
            active = window_state.get('bootstrap_window_active',False)
            state = {'running': running, 'pid':os.getpid(), 'block_wan': args.block_wan and not active,
                     'local_connectivity': args.local_connectivity,
                     'local_ntp': args.local_ntp and not active,
                     'observe_bootstrap': args.observe_bootstrap and not active,
                     'dns_queries_unique': len(observed_dns),
                     'scope': 'forwarded Mini IPv4 only', 'ipv6_blocked': False,
                     'ipv6_requirement': 'Separate router WAN IPv6 block required',
                     'updated': time.time(), 'counts': counts.copy(), 'speaker_ip': MINI_IP, 'recent_network_events': trace.snapshot()}
            state.update(window_state)
            state['capture_registration']=args.capture_registration
            write_stats_json(args.stats_json,state)
    link = conf.L2socket(iface=IFACE)
    def send(packet):
        with lock:
            link.send(packet)
    def received(packet):
        if packet.haslayer(IP) and packet.haslayer(DNS) and packet[DNS].qr == 0:
            question = packet[DNS].qd[0] if packet[DNS].qd else None
            if question:
                # Record names/types/destinations only. Bound both names and memory.
                name = question.qname.decode('ascii', errors='backslashreplace').rstrip('.').lower()[:253]
                if (window and packet[IP].src==MINI_IP and not packet[IP].frag
                        and not (int(packet[IP].flags)&1)):
                    if window.observe_dns(name,int(question.qtype)):
                        logging.info('Authorized one-time Google bootstrap window opened; seconds=%s; S3 stays local',
                                     args.bootstrap_window_seconds)
                identity = (name, int(question.qtype), packet[IP].dst)
                trace.add('dns',name=name,qtype=int(question.qtype),destination=packet[IP].dst)
                counts['dns_queries'] += 1
                if identity in observed_dns:
                    counts['dns_query_repeats'] += 1
                elif len(observed_dns) < 512:
                    observed_dns.add(identity)
                    logging.info('Observed Mini DNS query qname=%r qtype=%s dst=%s', *identity)
                else:
                    counts['dns_observation_overflow'] += 1
        if packet.haslayer(IP) and packet.haslayer(TCP) and packet[TCP].dport in (80, 443, 5228, 5229, 5230):
            identity = (packet[IP].dst, packet[TCP].sport, packet[TCP].dport, 'tcp')
            if identity not in observed_tls:
                if len(observed_tls) < 1024:
                    observed_tls.add(identity)
                    trace.add('tcp',destination=packet[IP].dst,source_port=int(packet[TCP].sport),destination_port=int(packet[TCP].dport),flags=str(packet[TCP].flags))
                    logging.info('Observed Mini TCP%s dst=%s source_port=%s flags=%s local=%s',
                                 packet[TCP].dport, packet[IP].dst, packet[TCP].sport,
                                 packet[TCP].flags, packet[IP].dst == PC_IP)
                else:
                    counts['tcp_observation_overflow'] += 1
        if packet.haslayer(IP) and packet.haslayer(UDP) and packet[UDP].dport == 123:
            identity = (packet[IP].dst, packet[UDP].sport, 123, 'udp')
            if identity not in observed_tls:
                if len(observed_tls) < 1024:
                    observed_tls.add(identity)
                    logging.info('Observed Mini UDP123 dst=%s source_port=%s local=%s',
                                 packet[IP].dst, packet[UDP].sport, packet[IP].dst == PC_IP)
                else:
                    counts['ntp_observation_overflow'] += 1
        reset=None
        if recovery is not None and not (window and window.snapshot().get('bootstrap_window_active',False)):
            reset=stale_connection_reset(packet,pc_mac,MINI_IP,MINI_MAC,PC_IP,recovery,LOCAL_CONNECTION_ACTIVE)
        if reset is not None:
            send(reset);counts['stale_https_resets']=counts.get('stale_https_resets',0)+1
            logging.info('[connection-recovery] speaker_ip=%s destination=%s source_port=%s obsolete_https_reset',MINI_IP,packet[IP].dst,packet[TCP].sport)
            return
        if window:
            forwarded = route_bootstrap_packet(packet,pc_mac,window,google_prefixes,counters=counts,
                local_connectivity=args.local_connectivity,local_ntp=args.local_ntp,
                observe_bootstrap=args.observe_bootstrap,capture_registration=args.capture_registration)
        else:
            forwarded = route_packet(packet, pc_mac, block_wan=args.block_wan, counters=counts,
                                     local_connectivity=args.local_connectivity, local_ntp=args.local_ntp,
                                     observe_bootstrap=args.observe_bootstrap)
        if forwarded is not None:
            send(forwarded)
            is_redirect = forwarded[IP].dst == MINI_IP and forwarded.haslayer(DNS) and forwarded[DNS].qr
            is_ntp = (forwarded[IP].dst == MINI_IP and forwarded.haslayer(UDP)
                      and forwarded[UDP].sport == 123)
            if not is_ntp:
                counts['dns' if is_redirect else 'relayed'] += 1
            if is_redirect:
                logging.info('Local DNS reply qname=%r qtype=%s answers=%s id=%s',
                             forwarded[DNS].qd[0].qname.decode('ascii', errors='backslashreplace')[:254],
                             forwarded[DNS].qd[0].qtype, forwarded[DNS].ancount, forwarded[DNS].id)
    sniffer = AsyncSniffer(iface=IFACE, store=False,
                           filter=f'ether src {MINI_MAC} and ether dst {pc_mac} and ip', prn=received)
    poison = Ether(src=pc_mac, dst=MINI_MAC) / ARP(op=2, psrc=ROUTER_IP, hwsrc=pc_mac,
                                                 pdst=MINI_IP, hwdst=MINI_MAC)
    restore = Ether(src=pc_mac if os.name != 'nt' else ROUTER_MAC, dst=MINI_MAC) / ARP(op=2, psrc=ROUTER_IP, hwsrc=ROUTER_MAC,
                                                     pdst=MINI_IP, hwdst=MINI_MAC)
    try:
        if not process_alive(args.server_pid):
            raise RuntimeError('Voice server is not running')
        sniffer.start()
        time.sleep(0.3)
        if not sniffer.running:
            raise RuntimeError('Packet forwarding did not start; ARP was not changed')
        logging.info('Ready: %s redirect; WAN IPv4=%s; IPv6 NOT blocked (requires router rule); max=%ss server=%s',
                     DOMAIN, 'dropped' if args.block_wan else 'relayed', args.seconds, args.server_pid)
        logging.info('Forwarder interface=%s MAC=%s IP=%s', IFACE, pc_mac, PC_IP)
        logging.info('Local connectivity DNS redirect=%s domain=%s; DNS query trace unique-limit=512',
                     args.local_connectivity, CONNECTIVITY_DOMAIN)
        logging.info('Local SNTP reply=%s; time source=PC system clock; WAN IPv4 blocked=%s',
                     args.local_ntp, args.block_wan)
        until = time.monotonic() + args.seconds if args.seconds else float('inf')
        write_stats(True)
        while time.monotonic() < until and process_alive(args.server_pid) and sniffer.running:
            send(poison)
            write_stats(True)
            time.sleep(1)
    finally:
        if callable(BEFORE_RESTORE):
            try:BEFORE_RESTORE()
            except Exception:logging.warning('[connection-recovery] transport shutdown failed; restoring network')
        for _ in range(5):
            send(restore)
            time.sleep(0.1)
        if sniffer.running:
            sniffer.stop()
        link.close()
        logging.info('Stopped; restored real router ARP; counts=%s', counts)
        write_stats(False)


if __name__ == '__main__':
    main()
