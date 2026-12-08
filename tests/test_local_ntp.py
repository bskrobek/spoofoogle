"""Deterministic packet-only tests; never opens a socket or sends traffic."""
import ipaddress
import struct
import unittest
from scapy.all import Ether, IP, IPv6, UDP, Raw, DNS, DNSQR
import probe_forwarder as p

PC_MAC = '02:11:22:33:44:55'
NOW = 1795735000.25


class LocalNtpTests(unittest.TestCase):
    def request(self, version=4, mode=3, length=48, tx=None):
        data = bytearray(48)
        data[0], data[2] = version << 3 | mode, 6
        data[40:48] = tx if tx is not None else struct.pack('!II', 3900000000, 123456789)
        return (Ether(src=p.MINI_MAC, dst=PC_MAC) / IP(src=p.MINI_IP, dst='216.239.35.0') /
                UDP(sport=45678, dport=123) / Raw(bytes(data[:length])))

    def route(self, request, **options):
        return p.route_packet(request, PC_MAC, block_wan=True, local_ntp=True,
                              ntp_clock=lambda: NOW, **options)

    def test_timestamps_mode_addresses_and_ports(self):
        for version in (3,4):
            request = self.request(version=version)
            counts = {}
            reply = self.route(request, counters=counts)
            data = bytes(reply[UDP].payload)
            self.assertEqual(len(data),48)
            self.assertEqual(data[:4],bytes((version << 3 | 4, 2, 6, 236)))
            self.assertEqual(data[12:16],ipaddress.IPv4Address(p.PC_IP).packed)
            self.assertEqual(data[16:24],p.ntp_timestamp(NOW-1))
            self.assertEqual(data[24:32],bytes(request[UDP].payload)[40:48])
            expected = struct.pack('!II', int(NOW)+2208988800, 2**30)
            self.assertEqual(data[32:40],expected)
            self.assertEqual(data[40:48],expected)
            self.assertEqual(struct.unpack('!II',data[4:12]),(655,655))
            self.assertEqual((reply[Ether].src,reply[Ether].dst),(PC_MAC,p.MINI_MAC))
            self.assertEqual((reply[IP].src,reply[IP].dst),('216.239.35.0',p.MINI_IP))
            self.assertEqual((reply[UDP].sport,reply[UDP].dport),(123,45678))
            self.assertEqual(counts,{'ntp_local':1})

    def test_invalid_mode_version_and_short_request_use_wan_drop(self):
        for request in (self.request(mode=4),self.request(version=2),self.request(length=47)):
            counts = {}
            self.assertIsNone(self.route(request,counters=counts))
            self.assertEqual(counts,{'dropped_ipv4_wan':1})

    def test_zero_timestamp_and_disabled_default(self):
        request = self.request(tx=bytes(8))
        self.assertEqual(bytes(self.route(request)[UDP].payload)[24:32],bytes(8))
        self.assertIsNone(p.route_packet(request,PC_MAC,block_wan=True))
        # API also requires WAN blocking before local SNTP activates.
        self.assertEqual(p.route_packet(request,PC_MAC,local_ntp=True)[IP].dst,'216.239.35.0')

    def test_scope_and_normal_dns(self):
        request = self.request()
        request[Ether].src = '02:00:00:00:00:01'
        self.assertIsNone(self.route(request))
        request = self.request()
        request[IP].src = '192.168.50.99'
        self.assertIsNone(self.route(request))
        self.assertIsNone(self.route(Ether(src=p.MINI_MAC,dst=PC_MAC)/IPv6(dst='2001:db8::1')/UDP(dport=123)))
        dns = Ether(src=p.MINI_MAC,dst=PC_MAC)/IP(src=p.MINI_IP,dst='8.8.8.8')/UDP(sport=2222,dport=53)/DNS(qd=DNSQR(qname=p.DOMAIN))
        self.assertEqual(self.route(dns)[DNS].an[0].rdata,p.PC_IP)


if __name__ == '__main__':
    unittest.main()


def setUpModule():
    global _packet_fixture
    from packet_test_config import activate
    _packet_fixture=activate()

def tearDownModule():
    _packet_fixture.close()
