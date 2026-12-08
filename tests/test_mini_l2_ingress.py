"""Crafted Ethernet tests only: fake capture and fake inbound injection."""
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scapy.all import Ether, IP, IPv6, TCP, UDP, Dot1Q, Raw, Padding
from cached_s3_nat import MiniNat, Decision, checksum
from mini_l2_ingress import L2Ingress
MINI_IP='192.168.50.10';PC_IP='192.168.50.20';MINI_MAC='02:00:00:00:00:10'

PC_MAC = '02:00:00:00:00:30'


class TrackedLock:
    def __init__(self):
        self.inner = threading.RLock()
        self.depth = 0

    def __enter__(self):
        self.inner.acquire()
        self.depth += 1
        return self

    def __exit__(self, *args):
        self.depth -= 1
        self.inner.release()


class IngressTests(unittest.TestCase):
    def setUp(self):
        self.nat = MiniNat(all_public_https=True)
        self.lock = TrackedLock()
        self.injected, self.errors, self.actions = [], [], []
        def inject(raw, if_index):
            self.assertGreater(self.lock.depth, 0)
            self.injected.append((raw, if_index))
        self.ingress = L2Ingress(self.nat, self.lock, PC_MAC, 15, inject,
                                 self.errors.append, self.actions.append)

    def packet(self, destination='142.251.98.113', source=MINI_IP,
               src_mac=MINI_MAC, dst_mac=PC_MAC, dport=443, sport=55001, flags='S'):
        return Ether(src=src_mac, dst=dst_mac)/IP(src=source, dst=destination)/TCP(
            sport=sport, dport=dport, flags=flags, seq=100, ack=200)/Raw(b'crafted-input')

    def test_public_syn_dnat_under_shared_lock_with_unchanged_tcp_payload(self):
        original = self.nat.process
        def process(raw, outbound):
            self.assertGreater(self.lock.depth, 0)
            self.assertFalse(outbound)
            return original(raw, outbound)
        self.nat.process = process
        packet = self.packet()
        self.assertTrue(self.ingress.accepts(packet))
        self.assertTrue(self.ingress.handle(packet))
        raw, if_index = self.injected[0]
        self.assertEqual(if_index, 15)
        self.assertEqual((IP(raw).src, IP(raw).dst), (MINI_IP, PC_IP))
        self.assertTrue(bytes(IP(raw)[TCP].payload) == b'crafted-input')
        self.assertEqual(self.actions, ['dnat'])
        ihl = (raw[0] & 15) * 4
        self.assertEqual(checksum(raw[:ihl]), 0)
        tcp = raw[ihl:]
        self.assertEqual(checksum(raw[12:20] + b'\x00\x06' + len(tcp).to_bytes(2, 'big') + tcp), 0)

    def test_foreign_macs_sources_local_private_and_other_protocols_dropped(self):
        cases = [self.packet(src_mac=PC_MAC), self.packet(dst_mac='02:00:00:00:00:40'),
            self.packet(source=PC_IP), self.packet(source='192.168.50.99'),
            self.packet(dport=80), self.packet(destination=PC_IP)]
        for address in ('192.168.50.1', '10.0.0.2', '172.16.0.2', '127.0.0.1',
                        '169.254.1.1', '224.0.0.251', '240.0.0.1', '192.0.2.1'):
            cases.append(self.packet(destination=address))
        cases += [Ether(src=MINI_MAC, dst=PC_MAC)/IPv6(src='::1', dst='::2')/TCP(dport=443),
                  Ether(src=MINI_MAC, dst=PC_MAC)/IP(src=MINI_IP, dst='8.8.8.8')/UDP(dport=443),
                  IP(src=MINI_IP, dst='8.8.8.8')/TCP(dport=443), b'not-an-ethernet-packet']
        for packet in cases:
            self.assertFalse(self.ingress.accepts(packet))
            self.assertFalse(self.ingress.handle(packet))
        self.assertFalse(self.injected)
        self.assertFalse(self.nat.flows)

    def test_vlan_qinq_and_fragments_are_not_injected(self):
        cases = [Ether(src=MINI_MAC, dst=PC_MAC)/Dot1Q(vlan=2)/IP(src=MINI_IP, dst='8.8.8.8')/TCP(dport=443),
            Ether(src=MINI_MAC, dst=PC_MAC)/Dot1Q(vlan=2)/Dot1Q(vlan=3)/IP(src=MINI_IP, dst='8.8.8.8')/TCP(dport=443)]
        for flags, offset in [('MF', 0), (0, 1)]:
            packet = self.packet()
            packet[IP].flags, packet[IP].frag = flags, offset
            cases.append(packet)
        for packet in cases:
            self.assertFalse(self.ingress.handle(packet))
        self.assertFalse(self.injected)

    def test_ethernet_padding_is_removed_before_ipv4_injection(self):
        packet = Ether(bytes(Ether(src=MINI_MAC, dst=PC_MAC)/IP(src=MINI_IP,
            dst='8.8.8.8')/TCP(sport=55001, dport=443, flags='S')) + b'\x00' * 12)
        self.assertTrue(self.ingress.handle(packet))
        self.assertEqual(len(self.injected[0][0]), 40)

    def test_nat_mapping_drops_collision_limit_and_missing_syn_are_preserved(self):
        self.assertFalse(self.ingress.handle(self.packet(flags='A')))
        self.assertEqual(self.actions[-1], 'drop_without_syn')
        self.assertTrue(self.ingress.handle(self.packet()))
        self.assertFalse(self.ingress.handle(self.packet(destination='8.8.8.8')))
        self.assertEqual(self.actions[-1], 'drop_port_collision')
        self.nat.max_mappings = 1
        self.assertFalse(self.ingress.handle(self.packet(sport=55002)))
        self.assertEqual(self.actions[-1], 'drop_mapping_limit')
        self.assertEqual(len(self.injected), 1)

    def test_non_dnat_result_is_never_injected(self):
        self.nat.all_public_https = False
        self.assertFalse(self.ingress.handle(self.packet()))
        self.assertEqual(self.actions, ['unchanged'])
        self.assertFalse(self.injected)

    def test_callback_error_fails_closed_once_without_payload_or_error_text(self):
        self.ingress.send_inbound = lambda *args: (_ for _ in ()).throw(RuntimeError('secret-payload'))
        with self.assertLogs(level='ERROR') as logs:
            self.assertFalse(self.ingress.handle(self.packet()))
            self.assertFalse(self.ingress.handle(self.packet(sport=55002)))
        self.assertEqual(self.errors, ['RuntimeError'])
        self.assertNotIn('secret-payload', '\n'.join(logs.output))
        self.assertFalse(self.ingress.accepts(self.packet()))

    def test_wrong_nat_output_fails_closed(self):
        self.nat.process = lambda raw, outbound: Decision(raw, 'dnat')
        with self.assertLogs(level='ERROR'):
            self.assertFalse(self.ingress.handle(self.packet()))
        self.assertEqual(self.errors, ['ValueError'])
        self.assertFalse(self.injected)

    def test_zero_inject_result_fails_closed(self):
        self.ingress.send_inbound = lambda *args: 0
        with self.assertLogs(level='ERROR'):
            self.assertFalse(self.ingress.handle(self.packet()))
        self.assertEqual(self.errors, ['OSError'])
        self.assertFalse(self.ingress.handle(self.packet(sport=55002)))

    def test_capture_callback_never_returns_scapy_printable_boolean(self):
        self.assertIsNone(self.ingress._capture(self.packet()))
        self.assertEqual(len(self.injected), 1)
        self.assertIsNone(self.ingress._capture(self.packet(source=PC_IP)))

    def test_start_failure_notifies_owner_and_never_enables_ingress(self):
        class BrokenSniffer:
            def __init__(self, **kwargs):
                self.running = False
            def start(self):
                raise OSError('private-capture-error-text')
        with patch('mini_l2_ingress.AsyncSniffer', BrokenSniffer), self.assertLogs(level='ERROR') as logs:
            with self.assertRaises(OSError):
                self.ingress.start()
        self.assertEqual(self.errors, ['OSError'])
        self.assertNotIn('private-capture-error-text', '\n'.join(logs.output))
        self.assertFalse(self.ingress.running)
        self.assertFalse(self.ingress.handle(self.packet()))
        self.ingress.stop()

    def test_capture_io_failure_after_readiness_notifies_owner_immediately(self):
        created = []
        class FailingCapture:
            def __init__(self, **kwargs):
                self.options, self.running, self.thread = kwargs, False, None
                created.append(self)
            def _run(self):
                raise OSError('private-pcap-error')
            def start(self):
                self.running = True
                self.options['started_callback']()
            def stop(self, join=False):
                self.running = False
        with patch('mini_l2_ingress.AsyncSniffer', FailingCapture):
            self.ingress.start()
            self.assertTrue(self.ingress.running)
            with self.assertLogs(level='ERROR') as logs, self.assertRaises(OSError):
                created[0]._run()
            self.assertEqual(self.errors, ['OSError'])
            self.assertNotIn('private-pcap-error', '\n'.join(logs.output))
            self.assertFalse(self.ingress.running)
            self.assertFalse(self.ingress.handle(self.packet()))
            self.ingress.stop()

    def test_stop_is_idempotent_and_disables_manual_callbacks(self):
        self.ingress.stop()
        self.ingress.stop()
        self.assertFalse(self.ingress.handle(self.packet()))
        self.assertFalse(self.injected)
        with self.assertRaises(RuntimeError):
            self.ingress.start()

    def test_explicit_start_uses_fake_sniffer_exact_bpf_and_mandatory_lfilter(self):
        calls = []
        class FakeSniffer:
            def __init__(self, **kwargs):
                self.options = kwargs
                self.running = False
                self.thread = None
                calls.append(self)
            def start(self):
                self.running = True
                self.options['started_callback']()
            def stop(self, join=False):
                self.running = False
        with patch('mini_l2_ingress.AsyncSniffer', FakeSniffer):
            self.assertFalse(calls)
            self.ingress.start()
            self.assertTrue(self.ingress.running)
            options = calls[0].options
            self.assertEqual(options['iface'], 'Wi-Fi')
            self.assertFalse(options['store'])
            self.assertIn('ether src ' + MINI_MAC, options['filter'])
            self.assertIn('ether dst ' + PC_MAC, options['filter'])
            self.assertIn('src host ' + MINI_IP, options['filter'])
            self.assertIn('tcp dst port 443', options['filter'])
            self.assertFalse(options['lfilter'](self.packet(src_mac=PC_MAC)))
            self.assertIsNone(options['prn'](self.packet(source=PC_IP)))
            self.ingress.stop()
            self.assertFalse(self.ingress.running)


if __name__ == '__main__':
    unittest.main(verbosity=2)


def setUpModule():
    global _packet_fixture
    from packet_test_config import activate
    _packet_fixture=activate()

def tearDownModule():
    _packet_fixture.close()
