"""Reviewable, opt-in WinDivert NAT for this owned Mini's cached shared API IPs.

Default is dry-run: no DLL is loaded and no driver handle is opened. --run may
load/start WinDivert through its documented Open API and requires Administrator.
No interface addresses, routes, DHCP, forwarding flags, firewall or ARP changes.
The eight addresses are shared Google frontends, not S3-exclusive; the existing
local TLS server must restrict services by SNI. This module never opens upstream.
--all-public-https expands NAT to public unicast IPv4 HTTPS from this Mini only;
local/private inbound HTTPS is observed but reinjected unchanged.
"""
import argparse
import ctypes
from dataclasses import dataclass
import ipaddress
import json
import logging
import os
import re
from pathlib import Path
import struct
import threading
import time

try:_network=json.loads(Path(__file__).with_name('linux_network.json').read_text(encoding='utf-8-sig'))
except (OSError,ValueError):_network={}
MINI_IP,PC_IP=_network.get('mini_ip',''),_network.get('local_ip','')
CACHED_IPS = frozenset(f'172.217.{part}.4' for part in range(112,120))
FILTER = ('ip and tcp and ((inbound and ip.SrcAddr == ' + MINI_IP +
          ' and tcp.DstPort == 443 and (' +
          ' or '.join('ip.DstAddr == ' + ip for ip in sorted(CACHED_IPS)) +
          ')) or (outbound and ip.SrcAddr == ' + PC_IP +
          ' and tcp.SrcPort == 443 and ip.DstAddr == ' + MINI_IP + '))')


def packet_filter(all_public_https=False):
    if not all_public_https:
        return FILTER
    # Observe all Mini inbound HTTPS, including local destinations, so absence
    # of eligible public traffic can be distinguished from no NETWORK visibility.
    return ('ip and tcp and ((inbound and ip.SrcAddr == '+MINI_IP+
            ' and tcp.DstPort == 443) or (outbound and ip.SrcAddr == '+PC_IP+
            ' and tcp.SrcPort == 443 and ip.DstAddr == '+MINI_IP+'))')


class WinDivertAddress(ctypes.Structure):
    # Official v2 header: UINT32 bitfield word, Reserved2, then 64-byte union.
    _fields_ = [('Timestamp',ctypes.c_int64), ('Flags',ctypes.c_uint32),
                ('Reserved2',ctypes.c_uint32), ('Data',ctypes.c_ubyte*64)]

    @property
    def outbound(self):
        return bool(self.Flags & (1 << 17))


assert ctypes.sizeof(WinDivertAddress) == 80
assert WinDivertAddress.Data.offset == 16


def inbound_address(if_index):
    """Documented NETWORK inbound injection address; no routing changes."""
    if not isinstance(if_index, int) or not 1 <= if_index <= 0xffffffff:
        raise ValueError('A valid IPv4 interface index is required')
    address = WinDivertAddress()
    struct.pack_into('<II', address.Data, 0, if_index, 0)
    return address


def checksum(raw):
    if len(raw) & 1:
        raw += b'\0'
    value = sum(struct.unpack('!' + 'H' * (len(raw)//2),raw))
    while value >> 16:
        value = (value & 65535) + (value >> 16)
    return (~value) & 65535


def parse_ipv4_tcp(raw):
    if len(raw)<40 or raw[0]>>4 != 4 or raw[9] != 6:
        return None
    ihl = (raw[0]&15)*4
    total = int.from_bytes(raw[2:4],'big')
    if ihl<20 or total != len(raw) or total<ihl+20 or int.from_bytes(raw[6:8],'big')&0x3fff:
        return None
    tcp_size = (raw[ihl+12]>>4)*4
    if tcp_size<20 or ihl+tcp_size>total:
        return None
    source,destination = str(ipaddress.IPv4Address(raw[12:16])),str(ipaddress.IPv4Address(raw[16:20]))
    sport,dport = struct.unpack_from('!HH',raw,ihl)
    return source,destination,sport,dport,raw[ihl+13],ihl


def rewrite_address(raw, offset, address, ihl):
    result = bytearray(raw)
    result[offset:offset+4] = ipaddress.IPv4Address(address).packed
    result[10:12] = b'\0\0'
    result[ihl+16:ihl+18] = b'\0\0'
    result[10:12] = struct.pack('!H',checksum(bytes(result[:ihl])))
    tcp = bytes(result[ihl:])
    pseudo = bytes(result[12:20]) + bytes((0,6)) + len(tcp).to_bytes(2,'big')
    result[ihl+16:ihl+18] = struct.pack('!H',checksum(pseudo+tcp))
    return bytes(result)


@dataclass
class Flow:
    original_ip: str
    last_seen: float
    established: bool = False
    close_at: float | None = None


@dataclass
class Decision:
    packet: bytes | None
    action: str


class MiniNat:
    def __init__(self, clock=time.monotonic, max_mappings=512, close_grace=30, pending_idle=120,
                 all_public_https=False):
        if not 1<=max_mappings<=512 or close_grace<0 or pending_idle<=0:
            raise ValueError('invalid bounded mapping policy')
        self.clock, self.max_mappings = clock,max_mappings
        self.close_grace,self.pending_idle = close_grace,pending_idle
        self.all_public_https=all_public_https
        self.flows = {}

    def eligible_destination(self,address):
        if not self.all_public_https:
            return address in CACHED_IPS
        ip=ipaddress.IPv4Address(address)
        return (ip.is_global and not any((ip.is_multicast,ip.is_reserved,ip.is_loopback,
                                         ip.is_link_local,ip.is_private)) and address!=PC_IP)

    def inbound_candidate(self,raw):
        parsed=parse_ipv4_tcp(raw)
        return bool(parsed and parsed[0]==MINI_IP and parsed[3]==443
                    and self.eligible_destination(parsed[1]))

    def prune(self, now=None):
        now = self.clock() if now is None else now
        stale = [port for port,flow in self.flows.items()
                 if (flow.close_at is not None and now>=flow.close_at)
                 or (not flow.established and flow.close_at is None and now-flow.last_seen>=self.pending_idle)]
        for port in stale:
            del self.flows[port]

    def process(self, raw, outbound):
        parsed = parse_ipv4_tcp(raw)
        if parsed is None:
            return Decision(raw,'unchanged')
        src,dst,sport,dport,flags,ihl = parsed
        now = self.clock()
        self.prune(now)
        if not outbound and src==MINI_IP and self.eligible_destination(dst) and dport==443:
            flow = self.flows.get(sport)
            if flow is not None and flow.original_ip != dst:
                return Decision(None,'drop_port_collision')
            if flow is None:
                if not flags&2 or flags&16:
                    return Decision(None,'drop_without_syn')
                if len(self.flows)>=self.max_mappings:
                    return Decision(None,'drop_mapping_limit')
                flow = self.flows[sport] = Flow(dst,now)
            elif flags&2 and not flags&16 and (flow.established or flow.close_at is not None):
                return Decision(None,'drop_reused_port')
            if flags&16 and not flags&2:
                flow.established = True
            action,offset,address = 'dnat',16,PC_IP
        elif outbound and src==PC_IP and dst==MINI_IP and sport==443:
            flow = self.flows.get(dport)
            if flow is None:
                return Decision(raw,'unchanged')
            action,offset,address = 'snat',12,flow.original_ip
        else:
            return Decision(raw,'unchanged')
        flow.last_seen = now
        if flags&5 and flow.close_at is None:  # FIN or RST: keep reverse mapping for late ACKs.
            flow.close_at = now+self.close_grace
        return Decision(rewrite_address(raw,offset,address,ihl),action)


def manifest(all_public_https=False,visibility_timeout=120,l2_ingress=False,if_index=None):
    return {'mode':'dry-run; no DLL loaded', 'layer':'NETWORK (0)', 'filter':packet_filter(all_public_https),
            'mini':MINI_IP, 'local_listener':PC_IP+':443', 'cached_destinations':sorted(CACHED_IPS),
            'all_public_https':all_public_https,
            'destination_scope':('All public unicast IPv4 HTTPS from this Mini; private/local destinations observed but unchanged'
                                 if all_public_https else 'Eight shared Google frontend IPs, not S3-only'),
            'service_restriction':'Local TLS backend enforces SNI routing; no upstream',
            'address_abi_bytes':ctypes.sizeof(WinDivertAddress), 'max_mappings':512,
            'port_collision_policy':'drop new conflicting destination; preserve existing mapping',
            'closing_grace_seconds':30, 'established_idle_expiry':False,
            'default_runtime_seconds':120, 'initial_inbound_visibility_timeout_seconds':visibility_timeout, 'ipv4_only':True,
            'network_configuration_changes':False,
            'l2_ingress':l2_ingress, 'interface_index':if_index if l2_ingress else None,
            'l2_scope':'Owned Mini source IP and MAC, PC destination MAC, public IPv4 TCP443 only',
            'runtime_effect':'--run calls WinDivertOpen, which can load/start the bundled driver',
            'validation_gate':'If no eligible foreign inbound packets are observed, stop and report; never enable IP forwarding',
            'dependency':'A separately verified official WinDivert 2.2 x64 DLL and signed driver',
            'sources':['https://www.reqrypt.org/windivert-doc.html',
                       'https://raw.githubusercontent.com/basil00/WinDivert/master/include/windivert.h']}


def server_alive(pid):
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32,ctypes.c_int,ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint32)]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x1000,False,pid)
    if not handle:
        return False
    try:
        code = ctypes.c_uint32()
        return bool(kernel.GetExitCodeProcess(handle,ctypes.byref(code))) and code.value==259
    finally:
        kernel.CloseHandle(handle)


def load_api(path):
    # Called only after explicit --run and server PID verification.
    dll = ctypes.WinDLL(str(path.resolve()),use_last_error=True)
    addr = ctypes.POINTER(WinDivertAddress)
    dll.WinDivertOpen.argtypes = [ctypes.c_char_p,ctypes.c_int,ctypes.c_int16,ctypes.c_uint64]
    dll.WinDivertOpen.restype = ctypes.c_void_p
    dll.WinDivertRecv.argtypes = [ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint,
                                  ctypes.POINTER(ctypes.c_uint),addr]
    dll.WinDivertSend.argtypes = dll.WinDivertRecv.argtypes
    dll.WinDivertRecv.restype = dll.WinDivertSend.restype = ctypes.c_int
    dll.WinDivertHelperCalcChecksums.argtypes = [ctypes.c_void_p,ctypes.c_uint,addr,ctypes.c_uint64]
    dll.WinDivertHelperCalcChecksums.restype = ctypes.c_int
    dll.WinDivertShutdown.argtypes = [ctypes.c_void_p,ctypes.c_int]
    dll.WinDivertClose.argtypes = [ctypes.c_void_p]
    dll.WinDivertShutdown.restype = dll.WinDivertClose.restype = ctypes.c_int
    return dll


def run(args):
    if not MINI_IP or not PC_IP:raise ValueError('Explicit compatibility network profile required')
    if not server_alive(args.server_pid):
        raise RuntimeError('Local backend PID is not running; driver not opened')
    if not args.dll.is_file():
        raise FileNotFoundError('Verified WinDivert DLL path not found')
    dll = load_api(args.dll)
    actual_filter=packet_filter(args.all_public_https)
    handle = dll.WinDivertOpen(actual_filter.encode('ascii'),0,0,0)
    if handle in (None,ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    stop = threading.Event()
    nat = MiniNat(all_public_https=args.all_public_https)
    nat_lock = threading.RLock()
    l2 = None
    counts = {'received':0,'inbound_observed':0,'inbound_candidates':0,'dnat':0,'snat':0,'unchanged':0,
              'drop_port_collision':0,'drop_without_syn':0,'drop_mapping_limit':0,'drop_reused_port':0}
    counts['l2_injected'] = 0
    errors = []
    started = time.monotonic()
    def save(reason):
        state = {'running':not stop.is_set(), 'pid':os.getpid(), 'reason':reason, 'server_pid':args.server_pid,
                 'all_public_https':args.all_public_https,'filter':actual_filter,
                 'visibility_timeout_seconds':args.visibility_timeout,
                 'elapsed_seconds':round(time.monotonic()-started,3), 'counts':counts.copy(),
                 'mappings':len(nat.flows), 'ip_forwarding_enabled_by_this_script':False}
        state['l2_ingress'] = args.l2_ingress
        state['interface_index'] = args.if_index if args.l2_ingress else None
        pending = args.state_json.with_suffix(args.state_json.suffix+'.tmp')
        pending.write_text(json.dumps(state,indent=2),encoding='utf-8')
        pending.replace(args.state_json)
    def ready(value,reason):
        if args.ready_file:
            state = {'ready':value,'pid':os.getpid(),'server_pid':args.server_pid,'phase':reason,
                     'filter':actual_filter,'all_public_https':args.all_public_https,
                     'visibility_timeout_seconds':args.visibility_timeout,'ipv4_only':True,'time':time.time()}
            state['l2_ingress'] = args.l2_ingress
            pending = args.ready_file.with_suffix(args.ready_file.suffix+'.tmp')
            pending.write_text(json.dumps(state,indent=2),encoding='utf-8')
            pending.replace(args.ready_file)
    def worker():
        buffer = ctypes.create_string_buffer(65575)
        while not stop.is_set():
            size,address = ctypes.c_uint(),WinDivertAddress()
            if not dll.WinDivertRecv(handle,buffer,len(buffer),ctypes.byref(size),ctypes.byref(address)):
                if not stop.is_set():
                    errors.append(f'recv error {ctypes.get_last_error()}')
                    stop.set()
                return
            raw = buffer.raw[:size.value]
            counts['received'] += 1
            if not address.outbound:
                counts['inbound_observed'] += 1
                if nat.inbound_candidate(raw):
                    counts['inbound_candidates'] += 1
            try:
                with nat_lock:
                    result = nat.process(raw,address.outbound)
                counts[result.action] += 1
                if result.packet is None:
                    logging.warning('NAT dropped packet: %s',result.action)
                    continue
                packet = ctypes.create_string_buffer(result.packet)
                if not dll.WinDivertHelperCalcChecksums(packet,len(result.packet),ctypes.byref(address),0):
                    raise ctypes.WinError(ctypes.get_last_error())
                sent = ctypes.c_uint()
                if not dll.WinDivertSend(handle,packet,len(result.packet),ctypes.byref(sent),ctypes.byref(address)):
                    raise ctypes.WinError(ctypes.get_last_error())
                if sent.value != len(result.packet):
                    raise RuntimeError('Partial WinDivertSend')
            except Exception as error:
                errors.append(str(error))
                stop.set()
    thread = threading.Thread(target=worker,name='mini-cached-nat',daemon=True)
    reason = 'stopped'
    def l2_error(error):
        label = error if isinstance(error, str) and re.fullmatch(r'[A-Za-z_]{1,80}', error) else type(error).__name__
        errors.append('L2 ingress failed: ' + label)
        stop.set()

    def send_inbound(raw, if_index):
        if stop.is_set():
            return
        address = inbound_address(if_index)
        packet = ctypes.create_string_buffer(raw)
        if not dll.WinDivertHelperCalcChecksums(packet,len(raw),ctypes.byref(address),0):
            raise ctypes.WinError(ctypes.get_last_error())
        sent = ctypes.c_uint()
        if not dll.WinDivertSend(handle,packet,len(raw),ctypes.byref(sent),ctypes.byref(address)):
            raise ctypes.WinError(ctypes.get_last_error())
        if sent.value != len(raw):
            raise RuntimeError('Partial L2 ingress injection')
        with nat_lock:
            counts['l2_injected'] += 1
            counts['inbound_candidates'] += 1
            counts['dnat'] += 1

    def l2_action(action):
        if action != 'dnat':
            with nat_lock:
                key = 'l2_' + action
                counts[key] = counts.get(key, 0) + 1

    try:
        logging.info('Starting explicit NETWORK NAT; all_public_https=%s filter=%s',args.all_public_https,actual_filter)
        thread.start()
        if args.l2_ingress:
            from mini_l2_ingress import L2Ingress
            l2 = L2Ingress(nat, nat_lock, args.pc_mac, args.if_index,
                           send_inbound, l2_error, on_action=l2_action)
            l2.start(iface='Wi-Fi')
        ready(True,'handle_open')
        while not stop.wait(1):
            if not counts['inbound_candidates'] and time.monotonic()-started>=args.visibility_timeout:
                reason=f'no eligible inbound observed within {args.visibility_timeout:g} seconds'
                break
            if args.seconds and time.monotonic()-started>=args.seconds:
                reason='time limit'
                break
            if not server_alive(args.server_pid):
                reason='backend stopped'
                break
            save('running')
        if errors:
            reason='error: '+errors[0]
    except KeyboardInterrupt:
        reason='interrupted'
    finally:
        stop.set()
        if l2 is not None:
            try:
                l2.stop()
            except Exception as error:
                errors.append('L2 stop failed: ' + type(error).__name__)
        dll.WinDivertShutdown(handle,1)
        thread.join(timeout=2)
        dll.WinDivertClose(handle)
        if not counts['inbound_candidates']:
            reason += '; no eligible inbound observed: NETWORK visibility unproved; do not enable IP forwarding'
        save(reason)
        ready(False,'stopped: '+reason)
        logging.info('Stopped: %s; counts=%s',reason,counts)
    return 1 if errors else 0


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--run',action='store_true',help='Explicitly open WinDivert and rewrite scoped packets')
    mode.add_argument('--dry-run',action='store_true',help='Print review manifest without loading a DLL (default)')
    parser.add_argument('--server-pid',type=int)
    parser.add_argument('--l2-ingress',action='store_true',
                        help='Inject only owned Mini public HTTPS captured on its gateway Ethernet path')
    parser.add_argument('--if-index',type=int,help='Validated IPv4 Wi-Fi interface index for inbound injection')
    parser.add_argument('--pc-mac',help='Validated Wi-Fi MAC; reject every other Ethernet destination')
    parser.add_argument('--seconds',type=int,default=120,help='Bounded test duration; 0 explicitly requests no time limit')
    parser.add_argument('--all-public-https',action='store_true',
                        help='NAT owned Mini public unicast IPv4 HTTPS; observe local/private HTTPS without rewriting it')
    parser.add_argument('--visibility-timeout',type=float,default=120,
                        help='Stop if no eligible inbound packet is seen within this many seconds (default 120)')
    parser.add_argument('--dll',type=Path,default=Path(__file__).parent/'tools'/'windivert'/'WinDivert.dll')
    parser.add_argument('--state-json',type=Path,default=Path(__file__).with_name('cached_s3_nat_state.json'))
    parser.add_argument('--ready-file',type=Path,help='Optional readiness JSON written only after handle Open succeeds')
    args=parser.parse_args(argv)
    if args.l2_ingress and (not args.if_index or not 1 <= args.if_index <= 0xffffffff or not args.pc_mac
            or not re.fullmatch(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}', args.pc_mac)):
        parser.error('--l2-ingress requires a valid --if-index and --pc-mac')
    if args.seconds<0:
        parser.error('--seconds must be nonnegative')
    if not 0<args.visibility_timeout<float('inf'):
        parser.error('--visibility-timeout must be positive and finite')
    if not args.run:
        print(json.dumps(manifest(args.all_public_https,args.visibility_timeout,
                                  args.l2_ingress,args.if_index),indent=2))
        return 0
    if not args.server_pid or args.server_pid<1:
        parser.error('--run requires a positive --server-pid')
    logging.basicConfig(level=logging.INFO,filename=str(Path(__file__).with_suffix('.log')),
                        format='%(asctime)s %(message)s',encoding='utf-8')
    return run(args)


if __name__=='__main__':
    raise SystemExit(main())
