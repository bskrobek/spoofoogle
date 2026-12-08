"""Synthetic packet checks for the authorized temporary exception; no networking."""
import ipaddress
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scapy.all import Ether, IP, TCP, UDP, DNS, DNSQR
import probe_forwarder as p

PC_MAC='02:11:22:33:44:55'


class Window:
    active=True
    def snapshot(self):
        return {'bootstrap_window_active':self.active}


class Prefixes:
    def allows(self,address):
        return (ipaddress.ip_address(address) in ipaddress.ip_network('142.250.0.0/15')
                or address=='8.8.8.8')


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.window=Window()
        self.counts={}

    def packet(self,destination='142.251.98.113',port=443):
        return Ether(src=p.MINI_MAC,dst=PC_MAC)/IP(src=p.MINI_IP,dst=destination)/TCP(sport=45678,dport=port)

    def route(self,packet):
        return p.route_bootstrap_packet(packet,PC_MAC,self.window,Prefixes(),counters=self.counts)

    def dns(self,name):
        return (Ether(src=p.MINI_MAC,dst=PC_MAC)/IP(src=p.MINI_IP,dst='8.8.8.8')/
                UDP(sport=45678,dport=53)/DNS(id=42,qd=DNSQR(qname=name)))

    def test_google_only_relay_and_automatic_closed_policy(self):
        packet=self.packet()
        forwarded=self.route(packet)
        self.assertEqual(forwarded[Ether].dst,p.ROUTER_MAC)
        self.assertEqual(bytes(forwarded[IP]),bytes(packet[IP]))
        self.assertEqual(self.counts['bootstrap_google_relayed'],1)
        self.window.active=False
        self.assertIsNone(self.route(packet))
        self.assertEqual(self.counts['dropped_ipv4_wan'],1)

    def test_s3_stays_local_in_both_phases(self):
        for active in (False,True):
            self.window.active=active
            response=self.route(self.dns(p.DOMAIN))
            self.assertEqual(response[DNS].qr,1)
            self.assertEqual(response[DNS].an[0].rdata,p.PC_IP)

    def test_capture_keeps_only_clients3_local_during_google_window(self):
        response=p.route_bootstrap_packet(self.dns('clients3.google.com'),PC_MAC,self.window,
            Prefixes(),capture_registration=True)
        self.assertEqual(response[DNS].qr,1)
        self.assertEqual(response[DNS].an[0].rdata,p.PC_IP)
        other=p.route_bootstrap_packet(self.dns('lycraservice-pa.googleapis.com'),PC_MAC,
            self.window,Prefixes(),capture_registration=True)
        self.assertEqual(other[DNS].qr,0)

    def test_google_bootstrap_dns_is_real_only_in_window(self):
        packet=self.dns('www.googleapis.com')
        forwarded=self.route(packet)
        self.assertEqual(forwarded[DNS].qr,0)
        self.assertEqual(forwarded[IP].dst,'8.8.8.8')
        self.window.active=False
        response=self.route(packet)
        self.assertEqual(response[DNS].qr,1)
        self.assertEqual(response[DNS].an[0].rdata,p.PC_IP)

    def test_non_google_disallowed_ports_and_fragments_never_relay(self):
        fragmented=self.packet()
        fragmented[IP].flags='MF'
        for packet in (self.packet('1.1.1.1'),self.packet(port=22),fragmented):
            self.assertIsNone(self.route(packet))
        self.assertEqual(self.counts['bootstrap_scope_dropped'],3)

    def test_foreign_mac_and_ip_are_ignored_and_lan_retains_existing_behavior(self):
        foreign=self.packet()
        foreign[Ether].src='02:00:00:00:00:01'
        self.assertIsNone(self.route(foreign))
        foreign=self.packet()
        foreign[IP].src='192.168.50.99'
        self.assertIsNone(self.route(foreign))
        self.assertIsNotNone(self.route(self.packet('192.168.50.1')))

    def test_windows_status_file_lock_is_nonfatal_and_next_write_recovers(self):
        with tempfile.TemporaryDirectory() as temporary:
            target=Path(temporary)/'wan_stats.json'
            with patch.object(p.Path,'replace',side_effect=PermissionError(5,'locked')), self.assertLogs(level='WARNING'):
                self.assertFalse(p.write_stats_json(target,{'block_wan':False}))
            self.window.active=False
            self.assertIsNone(self.route(self.packet()))
            self.assertTrue(p.write_stats_json(target,{'block_wan':True}))
            self.assertEqual(json.loads(target.read_text()),{'block_wan':True})


if __name__=='__main__':
    unittest.main()


def setUpModule():
    global _packet_fixture
    from packet_test_config import activate
    _packet_fixture=activate()

def tearDownModule():
    _packet_fixture.close()
