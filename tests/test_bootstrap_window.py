"""Pure timer and local JSON validation tests; no network/driver/packet APIs."""
import json
from pathlib import Path
import tempfile
import unittest

from bootstrap_window import BootstrapWindow, GooglePrefixes, MAX_PREFIX_BYTES


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.now, self.wall = 1000.0, 1700000000.0

    def window(self, seconds=150, arm_seconds=600):
        return BootstrapWindow(seconds, clock=lambda: self.now, wall_clock=lambda: self.wall,
                               arm_seconds=arm_seconds)

    def test_disabled_default_never_opens(self):
        window = self.window(0)
        self.assertEqual(window.snapshot()['bootstrap_window_phase'], 'disabled')
        self.assertFalse(window.observe_dns('clients1.google.com', 1))
        self.assertIsNone(window.snapshot()['expires_utc'])

    def test_only_exact_clients1_a_activates_once_and_expiry_is_exclusive(self):
        window = self.window()
        for name, qtype in [('other.google.com', 1), ('clients1.google.com', 28),
                            ('clients1.google.com', 'A'), ('clients1.google.com', True),
                            ('clients1.google.com.evil', 1)]:
            self.assertFalse(window.observe_dns(name, qtype))
        self.assertTrue(window.observe_dns(b'CLIENTS1.GOOGLE.COM.', 1))
        expiry = window.snapshot()['expires_utc']
        self.now += 149.999
        self.assertTrue(window.snapshot()['bootstrap_window_active'])
        self.assertFalse(window.observe_dns('clients1.google.com', 1))
        self.assertEqual(window.snapshot()['expires_utc'], expiry)
        self.now += 0.001
        self.assertEqual(window.snapshot()['bootstrap_window_phase'], 'closed')
        self.assertFalse(window.observe_dns('clients1.google.com', 1))

    def test_arm_expiry_is_exclusive_and_terminal(self):
        window = self.window(20)
        self.now += 600
        self.assertFalse(window.observe_dns('clients1.google.com', 1))
        self.assertEqual(window.snapshot()['bootstrap_window_phase'], 'arm_expired')
        self.now -= 500
        self.assertFalse(window.observe_dns('clients1.google.com', 1))
        self.assertIsNone(window.snapshot()['expires_utc'])

    def test_arm_just_before_expiry_allows_full_bounded_window(self):
        window = self.window(20)
        self.now += 599.999
        self.assertTrue(window.observe_dns('clients1.google.com', 1))
        self.assertEqual(window.snapshot()['remaining_seconds'], 20)
        self.now += 20
        self.assertEqual(window.snapshot()['bootstrap_window_phase'], 'closed')

    def test_wallclock_skew_cannot_extend_or_reopen_window(self):
        window = self.window(10)
        window.observe_dns('clients1.google.com', 1)
        expiry = window.snapshot()['expires_utc']
        self.wall -= 10**7
        self.now += 9
        self.assertEqual(window.snapshot()['remaining_seconds'], 1)
        self.assertEqual(window.snapshot()['expires_utc'], expiry)
        self.wall += 2 * 10**7
        self.now += 1
        self.assertEqual(window.snapshot()['bootstrap_window_phase'], 'closed')
        self.now -= 5
        self.assertFalse(window.snapshot()['bootstrap_window_active'])

    def test_duration_bounds(self):
        for seconds in (-1, 150.001, float('inf'), float('nan'), True, '150'):
            with self.assertRaises(ValueError):
                self.window(seconds)
        for arm in (0, -1, 600.001):
            with self.assertRaises(ValueError):
                self.window(10, arm)


class PrefixTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='google-prefix-unit-')
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'goog.json'

    def load(self, entries):
        self.path.write_text(json.dumps({'prefixes': entries}), encoding='utf-8')
        return GooglePrefixes(self.path)

    def test_valid_official_shape_ipv4_only_and_duplicates_deduplicated(self):
        prefixes = self.load([{'ipv4Prefix': '8.8.8.0/24'},
            {'ipv4Prefix': '216.239.32.0/19'}, {'ipv6Prefix': '2001:4860::/32'},
            {'ipv4Prefix': '8.8.8.0/24'}])
        self.assertEqual(len(prefixes), 2)
        self.assertEqual(len(prefixes.sha256), 64)
        for ip in ('8.8.8.8', '8.8.8.255', '216.239.35.12'):
            self.assertTrue(prefixes.allows(ip))
        for ip in ('8.8.9.0', '1.1.1.1', '192.168.50.53', '2001:4860::1',
                   '::ffff:8.8.8.8', 'google.com', 'invalid'):
            self.assertFalse(prefixes.allows(ip))

    def test_private_reserved_multicast_broad_and_noncanonical_prefixes_rejected(self):
        invalid = ('0.0.0.0/0', '8.0.0.0/7', '10.0.0.0/8', '127.0.0.0/8',
            '100.64.0.0/10', '169.254.0.0/16', '172.16.0.0/12', '192.168.0.0/16',
            '224.0.0.0/4', '240.0.0.0/8', '192.0.2.0/24', '198.18.0.0/15',
            '192.0.0.0/8', '8.8.8.1/24', '2001:4860::/32', 'garbage')
        for prefix in invalid:
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                self.load([{'ipv4Prefix': prefix}])

    def test_malformed_empty_wrong_type_and_too_many_entries_rejected(self):
        for entries in ([], [{'ipv6Prefix': '2001:4860::/32'}], [None], [{}],
                        [{'ipv4Prefix': 123}], [{'ipv4Prefix': '8.8.8.0/24'}] * 1001):
            with self.assertRaises(ValueError):
                self.load(entries)
        self.path.write_text('{broken-json', encoding='ascii')
        with self.assertRaises(ValueError):
            GooglePrefixes(self.path)

    def test_byte_bound_rejects_oversized_file_before_json_parsing(self):
        self.path.write_bytes(b' ' * (MAX_PREFIX_BYTES + 1))
        with self.assertRaisesRegex(ValueError, 'byte bound'):
            GooglePrefixes(self.path)


if __name__ == '__main__':
    unittest.main(verbosity=2)
