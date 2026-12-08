"""Owned-Mini Ethernet ingress -> injected NAT -> injected inbound sender.

Import/construction does not capture or transmit packets or load WinDivert.
Only explicit start() opens a Scapy capture. This module never sends Ethernet,
creates TCP sessions, changes routes or connects to an upstream. The caller
owns the WinDivert inbound sender and must share nat_lock with reverse NAT.
"""
import ipaddress
import logging
import re
import threading

from scapy.all import AsyncSniffer, Ether, IP
from cached_s3_nat import MINI_IP, PC_IP, parse_ipv4_tcp, _network

MINI_MAC = _network.get('mini_mac','')


def _public_unicast(address):
    ip = ipaddress.IPv4Address(address)
    return ip.is_global and not any((ip.is_private, ip.is_reserved, ip.is_multicast,
                                    ip.is_loopback, ip.is_link_local))


class L2Ingress:
    def __init__(self, nat, nat_lock, pc_mac, if_index, send_inbound, on_error,
                 on_action=None):
        pc_mac = pc_mac.lower()
        if not re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}', pc_mac) or pc_mac == MINI_MAC:
            raise ValueError('Expected a distinct PC Ethernet MAC')
        if isinstance(if_index, bool) or not isinstance(if_index, int) or not 0 < if_index < 2**32:
            raise ValueError('Expected a valid IPv4 interface index')
        if not all(callable(value) for value in (nat.process, send_inbound, on_error)):
            raise TypeError('NAT and injected callbacks must be callable')
        if on_action is not None and not callable(on_action):
            raise TypeError('Action callback must be callable')
        self.nat, self.nat_lock = nat, nat_lock
        self.pc_mac, self.if_index = pc_mac, if_index
        self.send_inbound, self.on_error, self.on_action = send_inbound, on_error, on_action
        self.bpf = (f'ether src {MINI_MAC} and ether dst {pc_mac} and ip '
                    f'and src host {MINI_IP} and tcp dst port 443')
        self._disabled = threading.Event()
        self._state_lock = threading.RLock()
        self._sniffer = None
        self._closed = False
        self.error_type = None

    @property
    def running(self):
        return bool(self._sniffer and self._sniffer.running and not self._disabled.is_set())

    def _raw_candidate(self, packet):
        if not isinstance(packet, Ether):
            return None
        # Direct Ethernet/IPv4 only: never accept VLAN/QinQ or inner-IP matches.
        if (packet.src.lower() != MINI_MAC or packet.dst.lower() != self.pc_mac
                or packet.type != 0x0800 or not isinstance(packet.payload, IP)):
            return None
        raw = bytes(packet.payload)
        if len(raw) < 20:
            return None
        total = int.from_bytes(raw[2:4], 'big')
        if total > len(raw) or total < 40:
            return None
        # Npcap may retain Ethernet padding beyond the IPv4 declared length.
        raw = raw[:total]
        parsed = parse_ipv4_tcp(raw)
        if not parsed or parsed[0] != MINI_IP or parsed[3] != 443:
            return None
        if parsed[1] == PC_IP or not _public_unicast(parsed[1]):
            return None
        return raw

    def accepts(self, packet):
        """Mandatory Scapy lfilter, independent of the BPF capture filter."""
        if self._disabled.is_set():
            return False
        try:
            return self._raw_candidate(packet) is not None
        except Exception as error:
            self._fail(error)
            return False

    def _action(self, action):
        if self.on_action is not None:
            self.on_action(action)

    def handle(self, packet):
        """Pure callback when supplied crafted packets and an injected sender."""
        if self._disabled.is_set():
            return False
        try:
            raw = self._raw_candidate(packet)
            if raw is None:
                return False
            with self.nat_lock:
                if self._disabled.is_set():
                    return False
                decision = self.nat.process(raw, outbound=False)
                if decision.action != 'dnat':
                    self._action(decision.action)
                    return False
                if decision.packet is None:
                    raise ValueError('DNAT decision has no packet')
                transformed = parse_ipv4_tcp(decision.packet)
                if (not transformed or transformed[0] != MINI_IP
                        or transformed[1] != PC_IP or transformed[3] != 443):
                    raise ValueError('NAT returned an invalid inbound destination')
                if self._disabled.is_set():
                    return False
                result = self.send_inbound(decision.packet, self.if_index)
                if result is not None and not result:
                    raise OSError('Inbound injection rejected')
                self._action('dnat')
            return True
        except Exception as error:
            self._fail(error)
            return False

    def _fail(self, error):
        with self._state_lock:
            if self.error_type is not None:
                return
            self.error_type = type(error).__name__
            self._disabled.set()
            sniffer = self._sniffer
        # This may run on the sniffer callback thread: never join itself.
        if sniffer is not None and getattr(sniffer, 'running', False):
            try:
                sniffer.stop(join=False)
            except Exception:
                pass
        logging.error('[mini-l2-ingress] stopped error_type=%s', self.error_type)
        try:
            self.on_error(self.error_type)
        except Exception:
            # Even a failing owner error handler cannot reopen packet ingress.
            pass

    def _capture(self, packet):
        # Scapy prints non-None prn results. Keep handle()'s testable bool private
        # to direct callers rather than printing one line per captured packet.
        self.handle(packet)

    def start(self, iface='Wi-Fi'):
        """Explicit capture start; returns only after capture readiness (<=5s).

        One instance supports one start/stop lifecycle. Capture failures notify
        on_error and raise, so the caller can close its own WinDivert handles.
        """
        with self._state_lock:
            if self._closed or self._disabled.is_set() or self._sniffer is not None:
                raise RuntimeError('Ingress cannot be started twice or after stop')
            ready = threading.Event()
            capture_errors = []
            try:
                self._sniffer = AsyncSniffer(iface=iface, store=False, filter=self.bpf,
                    lfilter=self.accepts, prn=self._capture, started_callback=ready.set)
                run = getattr(self._sniffer, '_run', None)
                if callable(run):
                    # Scapy normally stores capture-thread exceptions until
                    # join(). Notify the owner immediately in that same thread.
                    def guarded_run(*args, **kwargs):
                        try:
                            return run(*args, **kwargs)
                        except Exception as error:
                            capture_errors.append(error)
                            self._fail(error)
                            ready.set()  # Wake a start() still waiting for readiness.
                            raise
                    self._sniffer._run = guarded_run
                self._sniffer.start()
            except Exception as error:
                self._fail(error)
                raise
        # Do not hold the state lock while a capture-thread failure reports back.
        try:
            if not ready.wait(5) or not self._sniffer.running or self._disabled.is_set():
                failure = capture_errors[0] if capture_errors else getattr(self._sniffer, 'exception', None)
                if failure is not None:
                    raise failure
                raise RuntimeError('Ingress capture did not become ready')
        except Exception as error:
            self._fail(error)
            raise
        return self

    def stop(self):
        """Disable capture and wait for in-flight NAT/send before returning."""
        with self._state_lock:
            self._closed = True
            self._disabled.set()
            sniffer = self._sniffer
        if sniffer is not None:
            try:
                if getattr(sniffer, 'running', False):
                    sniffer.stop(join=False)
                thread = getattr(sniffer, 'thread', None)
                if thread is not None and thread is not threading.current_thread():
                    sniffer.join(timeout=3)
                    if thread.is_alive():
                        raise TimeoutError('Ingress capture did not stop')
            except Exception as error:
                self._fail(error)
        with self.nat_lock:
            pass  # A barrier for manual/in-flight callbacks and reverse NAT.
