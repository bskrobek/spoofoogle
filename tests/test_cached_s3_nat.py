"""Offline NAT byte tests. No WinDivert DLL loading, handles or packet transmission."""
import contextlib
import ctypes
import io
import ipaddress
import json
import unittest
from unittest.mock import patch
from scapy.all import IP, IPv6, TCP, Raw
import cached_s3_nat as n


class CachedNatTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.nat=n.MiniNat(clock=lambda:self.now)

    def incoming(self, port=50001, destination='172.217.112.4', flags='S', source='192.168.50.10', payload=b''):
        return bytes(IP(src=source,dst=destination)/TCP(sport=port,dport=443,flags=flags,seq=100,ack=200)/Raw(payload))

    def outgoing(self, port=50001, flags='SA', source='192.168.50.20', destination='192.168.50.10', payload=b''):
        return bytes(IP(src=source,dst=destination)/TCP(sport=443,dport=port,flags=flags,seq=200,ack=101)/Raw(payload))

    def check_checksums(self, raw):
        ihl=(raw[0]&15)*4
        self.assertEqual(n.checksum(raw[:ihl]),0)
        tcp=raw[ihl:]
        self.assertEqual(n.checksum(raw[12:20]+bytes((0,6))+len(tcp).to_bytes(2,'big')+tcp),0)

    def test_v2_address_abi_and_direction_bit(self):
        self.assertEqual(ctypes.sizeof(n.WinDivertAddress),80)
        self.assertEqual(n.WinDivertAddress.Data.offset,16)
        address=n.WinDivertAddress()
        self.assertFalse(address.outbound)
        address.Flags=1<<17
        self.assertTrue(address.outbound)

    def test_syn_and_reply_bidirectional_mapping_preserves_tcp(self):
        incoming=self.incoming()
        first=self.nat.process(incoming,False)
        self.assertEqual(first.action,'dnat')
        self.assertEqual(IP(first.packet).dst,n.PC_IP)
        self.assertEqual(bytes(IP(first.packet)[TCP])[:16],bytes(IP(incoming)[TCP])[:16])
        reply=self.outgoing(payload=b'tls bytes')
        result=self.nat.process(reply,True)
        self.assertEqual(result.action,'snat')
        self.assertEqual(IP(result.packet).src,'172.217.112.4')
        self.assertEqual(bytes(IP(result.packet)[TCP].payload),b'tls bytes')
        self.assertEqual(IP(result.packet)[TCP].seq,200)
        self.check_checksums(first.packet)
        self.check_checksums(result.packet)
        self.nat.process(self.incoming(flags='A'),False)
        self.assertTrue(self.nat.flows[50001].established)

    def test_all_eight_destinations_scoped(self):
        self.assertEqual(len(n.CACHED_IPS),8)
        for index,address in enumerate(sorted(n.CACHED_IPS)):
            self.assertEqual(self.nat.process(self.incoming(51000+index,address),False).action,'dnat')
            response=self.nat.process(self.outgoing(51000+index),True)
            self.assertEqual(IP(response.packet).src,address)
        self.assertEqual(len(self.nat.flows),8)

    def test_foreign_local_and_other_public_peers_unchanged(self):
        cases=[(self.incoming(source='192.168.50.99'),False),
               (self.incoming(destination=n.PC_IP),False),
               (self.incoming(destination='8.8.8.8'),False),
               (self.outgoing(),True),
               (self.outgoing(destination='192.168.50.99'),True),
               (self.incoming(),True)]
        for raw,direction in cases:
            result=self.nat.process(raw,direction)
            self.assertEqual((result.packet,result.action),(raw,'unchanged'))
        self.assertEqual(self.nat.flows,{})

    def test_collision_fails_closed_without_overwriting_original(self):
        self.nat.process(self.incoming(),False)
        result=self.nat.process(self.incoming(destination='172.217.113.4'),False)
        self.assertEqual((result.packet,result.action),(None,'drop_port_collision'))
        self.assertEqual(self.nat.flows[50001].original_ip,'172.217.112.4')

    def test_capacity_and_missing_syn_fail_closed(self):
        nat=n.MiniNat(clock=lambda:self.now,max_mappings=1)
        self.assertEqual(nat.process(self.incoming(flags='A'),False).action,'drop_without_syn')
        nat.process(self.incoming(),False)
        self.assertEqual(nat.process(self.incoming(port=50002),False).action,'drop_mapping_limit')
        self.assertEqual(len(nat.flows),1)

    def test_open_established_flow_never_pruned_for_idle(self):
        self.nat.process(self.incoming(),False)
        self.nat.process(self.incoming(flags='A'),False)
        self.now=1000000
        self.nat.prune()
        self.assertIn(50001,self.nat.flows)
        self.assertEqual(self.nat.process(self.incoming(),False).action,'drop_reused_port')

    def test_fin_and_rst_keep_mapping_for_30_second_grace(self):
        for flags in ('FA','R'):
            nat=n.MiniNat(clock=lambda:self.now)
            self.now=0
            nat.process(self.incoming(),False)
            nat.process(self.outgoing(flags=flags),True)
            self.now=29
            self.assertEqual(nat.process(self.incoming(flags='A'),False).action,'dnat')
            self.assertEqual(nat.flows[50001].close_at,30)
            self.now=30
            nat.prune()
            self.assertNotIn(50001,nat.flows)

    def test_pending_handshake_idle_expiry(self):
        self.nat.process(self.incoming(),False)
        self.now=120
        self.nat.prune()
        self.assertEqual(self.nat.flows,{})

    def test_options_payload_checksum_and_unsupported_inputs(self):
        raw=bytes(IP(src=n.MINI_IP,dst='172.217.114.4',options=b'\x01\x01\x01\x01')/
                  TCP(sport=50011,dport=443,flags='S',options=[('MSS',1200)])/Raw(b'odd'))
        result=self.nat.process(raw,False)
        self.assertEqual(result.action,'dnat')
        self.check_checksums(result.packet)
        for packet in (b'short',bytes(IPv6(src='2001:db8::1',dst='2001:db8::2')/TCP(dport=443)),
                       bytes(IP(src=n.MINI_IP,dst='172.217.114.4',flags='MF')/TCP(dport=443))):
            self.assertEqual(self.nat.process(packet,False).packet,packet)

    def test_default_dry_run_never_loads_library_or_opens_driver(self):
        with patch.object(n,'load_api',side_effect=AssertionError('must not load DLL')), patch.object(
                n,'run',side_effect=AssertionError('must not enter runtime')),contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(n.main([]),0)
        data=json.loads(output.getvalue())
        self.assertEqual(data['filter'],n.FILTER)
        self.assertEqual(data['address_abi_bytes'],80)
        self.assertFalse(data['network_configuration_changes'])


class AllPublicNatTests(unittest.TestCase):
    def packet(self,destination,source='192.168.50.10',dport=443):
        return bytes(IP(src=source,dst=destination)/TCP(sport=54001,dport=dport,flags='S'))

    def test_public_outside_eight_is_opt_in_and_reply_restores_original(self):
        raw=self.packet('142.250.130.139')
        default=n.MiniNat()
        self.assertEqual(default.process(raw,False).packet,raw)
        self.assertFalse(default.inbound_candidate(raw))
        nat=n.MiniNat(all_public_https=True)
        self.assertTrue(nat.inbound_candidate(raw))
        result=nat.process(raw,False)
        self.assertEqual((result.action,IP(result.packet).dst),('dnat',n.PC_IP))
        reply=bytes(IP(src=n.PC_IP,dst=n.MINI_IP)/TCP(sport=443,dport=54001,flags='SA'))
        result=nat.process(reply,True)
        self.assertEqual((result.action,IP(result.packet).src),('snat','142.250.130.139'))

    def test_private_pc_loopback_link_local_reserved_and_multicast_unchanged(self):
        nat=n.MiniNat(all_public_https=True)
        for destination in (n.PC_IP,'192.168.50.1','10.1.2.3','172.20.1.2','127.0.0.1',
                            '169.254.1.2','224.0.0.251','240.0.0.1','192.0.2.1'):
            raw=self.packet(destination)
            self.assertFalse(nat.inbound_candidate(raw))
            self.assertEqual((nat.process(raw,False).packet,nat.process(raw,False).action),(raw,'unchanged'))
        self.assertEqual(nat.flows,{})

    def test_eight_default_preserved_foreign_source_and_other_port_ignored(self):
        for enabled in (False,True):
            nat=n.MiniNat(all_public_https=enabled)
            self.assertEqual(nat.process(self.packet('172.217.112.4'),False).action,'dnat')
            for raw in (self.packet('142.250.130.139',source='192.168.50.99'),
                        self.packet('142.250.130.139',dport=80)):
                self.assertFalse(nat.inbound_candidate(raw))
                self.assertEqual(nat.process(raw,False).packet,raw)

    def test_opt_in_dry_manifest_uses_actual_observation_filter_and_120_seconds(self):
        with patch.object(n,'load_api',side_effect=AssertionError('must not load DLL')), patch.object(
                n,'run',side_effect=AssertionError('must not enter runtime')),contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(n.main(['--all-public-https']),0)
        report=json.loads(output.getvalue())
        self.assertTrue(report['all_public_https'])
        self.assertEqual(report['initial_inbound_visibility_timeout_seconds'],120)
        self.assertEqual(n.packet_filter(),n.FILTER)
        self.assertNotIn('ip.DstAddr == 172.217.',report['filter'])
        self.assertIn('inbound and ip.SrcAddr == '+n.MINI_IP,report['filter'])


class InboundInjectionTests(unittest.TestCase):
    def test_address_uses_ipv4_interface_and_inbound_network_direction(self):
        import struct
        address = n.inbound_address(23)
        self.assertFalse(address.outbound)
        self.assertEqual(address.Flags, 0)
        self.assertEqual(struct.unpack_from('<II', address.Data), (23, 0))

    def test_invalid_interface_is_rejected_before_injection(self):
        for value in (None, '23', 0, -1, 0x100000000):
            with self.subTest(value=value), self.assertRaises(ValueError):
                n.inbound_address(value)

    def test_l2_dry_run_does_not_load_driver(self):
        with patch.object(n, 'load_api', side_effect=AssertionError('no DLL')), patch.object(
                n, 'run', side_effect=AssertionError('no runtime')), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(n.main(['--l2-ingress', '--if-index', '23',
                                     '--pc-mac', '02:11:22:33:44:55', '--all-public-https']), 0)
        report = json.loads(output.getvalue())
        self.assertTrue(report['l2_ingress'])
        self.assertFalse(report['network_configuration_changes'])
        self.assertEqual(report['interface_index'], 23)


if __name__=='__main__':
    unittest.main()


def setUpModule():
    global _packet_fixture
    from packet_test_config import activate
    _packet_fixture=activate()

def tearDownModule():
    _packet_fixture.close()
