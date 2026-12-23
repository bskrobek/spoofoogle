import socket
import subprocess
import sys
import unittest
from pathlib import Path
from egress_policy import EgressPolicy


class EgressTests(unittest.TestCase):
    def test_google_dns_blocked_before_resolver_runs(self):
        calls = []
        policy = EgressPolicy(lan='192.168.50.0/24',resolver=lambda *a, **k: calls.append(a))
        with self.assertRaises(PermissionError):
            policy.resolve('assistant-s3-pa.googleapis.com', 443)
        self.assertEqual(calls, [])

    def test_lan_still_allowed(self):
        policy = EgressPolicy(lan='192.168.50.0/24',)
        for address in [('192.168.50.53', 8009), ('127.0.0.1', 443), ('fe80::1%12', 5353), ('224.0.0.251', 5353)]:
            policy.check_connect(address)

    def test_arbitrary_ipv4_ipv6_connections_blocked(self):
        policy = EgressPolicy(lan='192.168.50.0/24',)
        for address in [('8.8.8.8', 443), ('1.1.1.1', 53), ('142.250.120.138', 443), ('2a00:1450:4001:800::200e', 443)]:
            with self.subTest(address=address), self.assertRaises(PermissionError):
                policy.check_connect(address)

    def test_only_resolved_api_on_tcp443_allowed(self):
        policy = EgressPolicy(lan='192.168.50.0/24',resolver=lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('203.0.113.7', 443))])
        policy.resolve('api.deepseek.com', 443)
        policy.check_connect(('203.0.113.7', 443))
        with self.assertRaises(PermissionError):
            policy.check_connect(('203.0.113.7', 80))
        with self.assertRaises(PermissionError):
            policy.check_connect(('203.0.113.7', 443), udp=True)

    def test_local_name_cannot_escape_to_internet(self):
        policy = EgressPolicy(lan='192.168.50.0/24',resolver=lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('8.8.8.8', 443))])
        with self.assertRaises(PermissionError):
            policy.resolve('speaker.local', 443)

    def test_actual_python_audit_blocks_before_network(self):
        script = """from egress_policy import EgressPolicy
import socket
p=EgressPolicy(lan='192.168.50.0/24',)
p.install()
blocked=0
for operation in [lambda:socket.getaddrinfo('www.google.com',443),lambda:socket.socket().connect(('8.8.8.8',443)),lambda:socket.socket(socket.AF_INET,socket.SOCK_DGRAM).sendto(b'test',('8.8.8.8',53))]:
    try: operation()
    except PermissionError: blocked+=1
assert blocked==3,blocked
print('blocked before network')
"""
        result = subprocess.run([sys.executable, '-B', '-c', script], cwd=Path(__file__).parent,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('blocked before network', result.stdout)

    def test_connected_stream_sendmsg_without_address_is_allowed_while_udp_is_blocked(self):
        policy = EgressPolicy(lan='192.168.50.0/24')
        tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(tcp.close)
        self.addCleanup(udp.close)
        policy.audit('socket.sendmsg', (tcp, None))
        with self.assertRaises(PermissionError):
            policy.audit('socket.sendmsg', (udp, None))
        with self.assertRaises(PermissionError):
            policy.audit('socket.sendmsg', (udp, ('8.8.8.8', 53)))
        with self.assertRaises(PermissionError):
            policy.audit('socket.sendmsg', (tcp, ('8.8.8.8', 443)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
