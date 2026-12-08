"""Packet-only bootstrap alias tests. No listeners, packet capture or transmission."""
import unittest
from scapy.all import Ether, IP, UDP, TCP, DNS, DNSQR
import probe_forwarder as p

PC_MAC = '02:11:22:33:44:55'
EXPECTED = frozenset(('www.googleapis.com', 'homeplatformmesh-pa.googleapis.com',
                      'lycraservice-pa.googleapis.com', 'gcm-http.googleapis.com',
                      'play.googleapis.com', 'android.clients.google.com',
                      'clients3.google.com', 'tools.google.com', 'www.gstatic.com'))


class BootstrapDnsTests(unittest.TestCase):
    def query(self, name, qtype='A'):
        return (Ether(src=p.MINI_MAC,dst=PC_MAC) / IP(src=p.MINI_IP,dst='8.8.8.8') /
                UDP(sport=45678,dport=53) / DNS(id=82,qd=DNSQR(qname=name,qtype=qtype)))

    def test_only_explicit_bootstrap_aliases_opt_in_A_and_AAAA(self):
        self.assertEqual(p.BOOTSTRAP_DOMAINS,EXPECTED)
        for name in EXPECTED:
            for qtype,answers in (('A',1),('AAAA',0)):
                with self.subTest(name=name,qtype=qtype):
                    request = self.query(name,qtype)
                    self.assertIsNone(p.route_packet(request,PC_MAC,block_wan=True))
                    reply = p.route_packet(request,PC_MAC,block_wan=True,observe_bootstrap=True)
                    self.assertEqual((reply[IP].src,reply[IP].dst),('8.8.8.8',p.MINI_IP))
                    self.assertEqual((reply[UDP].sport,reply[UDP].dport),(53,45678))
                    self.assertEqual(reply[DNS].id,82)
                    self.assertEqual(reply[DNS].ancount,answers)
                    if answers:
                        self.assertEqual(reply[DNS].an[0].rdata,p.PC_IP)

    def test_unknown_names_and_public_https_stay_blocked(self):
        for name in ('other.googleapis.com','googleapis.com','www.googleapis.com.attacker.example',
                     'prefixwww.googleapis.com', 'android.clients.google.com.attacker.example',
                     'prefixandroid.clients.google.com', p.CONNECTIVITY_DOMAIN):
            counts = {}
            self.assertIsNone(p.route_packet(self.query(name),PC_MAC,block_wan=True,
                                              counters=counts,observe_bootstrap=True))
            self.assertEqual(counts,{'dropped_ipv4_wan':1})
        packet = Ether(src=p.MINI_MAC,dst=PC_MAC)/IP(src=p.MINI_IP,dst='8.8.8.8')/TCP(dport=443)
        self.assertIsNone(p.route_packet(packet,PC_MAC,block_wan=True,observe_bootstrap=True))

    def test_s3_unchanged_and_foreign_mac_ignored(self):
        for enabled in (False,True):
            reply = p.route_packet(self.query(p.DOMAIN),PC_MAC,block_wan=True,observe_bootstrap=enabled)
            self.assertEqual(reply[DNS].an[0].rdata,p.PC_IP)
        packet = self.query('www.googleapis.com')
        packet[Ether].src = '02:00:00:00:00:01'
        counts = {}
        self.assertIsNone(p.route_packet(packet,PC_MAC,block_wan=True,counters=counts,observe_bootstrap=True))
        self.assertEqual(counts,{})


if __name__ == '__main__':
    unittest.main()


def setUpModule():
    global _packet_fixture
    from packet_test_config import activate
    _packet_fixture=activate()

def tearDownModule():
    _packet_fixture.close()
