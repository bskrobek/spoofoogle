import unittest
from orphan_connection_recovery import OrphanConnectionRecovery,stale_connection_reset

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.now=0;self.recovery=OrphanConnectionRecovery(clock=lambda:self.now)
    def check(self,flags=16,active=False,port=1234):
        return self.recovery.inspect('203.0.113.1',port,flags,active)
    def test_requires_repeated_orphan_ack(self):
        self.assertFalse(self.check());self.now=1;self.assertFalse(self.check())
        self.now=2;self.assertTrue(self.check())
    def test_live_session_is_never_reset(self):
        for self.now in range(10):self.assertFalse(self.check(active=True))
        self.assertEqual(len(self.recovery.flows),0)
    def test_new_syn_has_handshake_grace(self):
        self.assertFalse(self.check(flags=2));self.assertFalse(self.check())
        self.now=3;self.assertFalse(self.check());self.now=5;self.assertTrue(self.check())
    def test_closing_packets_do_not_get_resets(self):
        self.check();self.now=3
        for flags in (1,4,17,20):self.assertFalse(self.check(flags=flags))
    def test_cooldown_and_rate_are_bounded(self):
        self.check();self.now=3;self.assertTrue(self.check());self.now=4;self.assertFalse(self.check())
        self.now=34;self.assertTrue(self.check())
        for port in range(20):self.check(port=port)
        self.now=38
        self.assertEqual(sum(self.check(port=p) for p in range(20)),6)
    def test_flow_memory_is_bounded(self):
        for port in range(300):self.check(port=port)
        self.assertLessEqual(len(self.recovery.flows),128)
    def packet(self,**changes):
        from scapy.all import Ether,IP,TCP
        return Ether(src='aa:bb:cc:dd:ee:02',dst='aa:bb:cc:dd:ee:04')/IP(src='192.168.50.49',dst=changes.get('dst','203.0.113.1'))/TCP(sport=1234,dport=changes.get('dport',443),flags='A',ack=12345)/b'not retained'
    def reset(self,packet,active=False):
        return stale_connection_reset(packet,'aa:bb:cc:dd:ee:04','192.168.50.49','aa:bb:cc:dd:ee:02','192.168.50.56',self.recovery,lambda port:active)
    def test_reset_only_reverses_connection_metadata(self):
        from scapy.all import IP,TCP
        packet=self.packet();self.assertIsNone(self.reset(packet));self.now=3;reset=self.reset(packet)
        self.assertEqual(reset[IP].dst,'192.168.50.49');self.assertEqual(reset[IP].src,'203.0.113.1')
        self.assertEqual(reset[TCP].seq,12345);self.assertEqual(int(reset[TCP].flags),4)
        self.assertEqual(bytes(reset[TCP].payload),b'')
    def test_lan_other_devices_and_other_ports_untouched(self):
        from scapy.all import IP,Ether
        packets=[self.packet(dst='192.168.50.2'),self.packet(dport=80),self.packet(dst='224.0.0.1')]
        other=self.packet();other[IP].src='192.168.50.32';packets.append(other)
        other=self.packet();other[Ether].dst='aa:bb:cc:dd:ee:06';packets.append(other)
        for packet in packets:
            self.reset(packet);self.now+=3;self.assertIsNone(self.reset(packet))
    def test_live_nat_connection_is_untouched(self):
        packet=self.packet();self.reset(packet);self.now=3;self.assertIsNone(self.reset(packet,active=True))
