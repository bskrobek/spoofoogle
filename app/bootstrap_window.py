"""Pure one-shot bootstrap timer and bounded Google IPv4-prefix lookup.

No capture, DNS request, network operation, driver or background thread exists
here. Callers enforce packet policy. A window activates at most once per object;
do not recreate an object to rearm an already authorized one-time experiment.
"""
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import math
from pathlib import Path
import threading
import time

MAX_SECONDS = 150
MAX_ARM_SECONDS = 600
MAX_PREFIX_BYTES = 200_000
MAX_PREFIX_ENTRIES = 1000


def _duration(value, *, maximum, allow_zero):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0 or value > maximum
            or (not allow_zero and value == 0)):
        raise ValueError('Bootstrap duration is outside the bounded policy')
    return float(value)


class BootstrapWindow:
    def __init__(self, seconds=0, clock=time.monotonic, wall_clock=time.time,
                 arm_seconds=600):
        self.seconds = _duration(seconds, maximum=MAX_SECONDS, allow_zero=True)
        arm_seconds = _duration(arm_seconds, maximum=MAX_ARM_SECONDS, allow_zero=False)
        self.clock, self.wall_clock = clock, wall_clock
        self._last_now = float(clock())
        if not math.isfinite(self._last_now):
            raise ValueError('Invalid monotonic clock')
        self._arm_deadline = self._last_now + arm_seconds
        self._deadline = None
        self._expires_utc = None
        self._phase = 'disabled' if not self.seconds else 'armed'
        self._lock = threading.RLock()

    def _refresh(self):
        current = float(self.clock())
        if not math.isfinite(current):
            # Unexpected clock failures must never keep a window open.
            if self._phase in ('armed', 'active'):
                self._phase = 'closed'
            raise ValueError('Invalid monotonic clock')
        self._last_now = max(self._last_now, current)
        if self._phase == 'armed' and self._last_now >= self._arm_deadline:
            self._phase = 'arm_expired'
        elif self._phase == 'active' and self._last_now >= self._deadline:
            self._phase = 'closed'
        return self._last_now

    def observe_dns(self, name, qtype):
        """True only on activation by clients1.google.com A; never extends it."""
        with self._lock:
            now = self._refresh()
            if self._phase != 'armed':
                return False
            if isinstance(name, bytes):
                try:
                    name = name.decode('ascii')
                except UnicodeError:
                    return False
            if (not isinstance(name, str) or not name.isascii()
                    or name.rstrip('.').lower() != 'clients1.google.com'
                    or isinstance(qtype, bool) or not isinstance(qtype, int) or qtype != 1):
                return False
            wall_expiry = float(self.wall_clock()) + self.seconds
            if not math.isfinite(wall_expiry):
                raise ValueError('Invalid wall clock')
            expires = datetime.fromtimestamp(wall_expiry, timezone.utc).isoformat()
            self._deadline = now + self.seconds
            self._expires_utc = expires
            self._phase = 'active'
            return True

    def snapshot(self):
        with self._lock:
            now = self._refresh()
            active = self._phase == 'active'
            return {'bootstrap_window_active': active, 'bootstrap_window_phase': self._phase,
                    'remaining_seconds': max(0.0, self._deadline - now) if active else 0.0,
                    'expires_utc': self._expires_utc}


# Reject even partially non-public networks, not just networks whose endpoints
# happen to look public. These cannot authorize unicast Google WAN traffic.
_NON_PUBLIC = tuple(ipaddress.IPv4Network(value) for value in (
    '0.0.0.0/8', '10.0.0.0/8', '100.64.0.0/10', '127.0.0.0/8',
    '169.254.0.0/16', '172.16.0.0/12', '192.0.0.0/24', '192.0.2.0/24',
    '192.168.0.0/16', '198.18.0.0/15', '198.51.100.0/24', '203.0.113.0/24',
    '224.0.0.0/4', '240.0.0.0/4'))


class GooglePrefixes:
    """Load a previously downloaded official goog.json; never downloads it.

    Structural validation is not source authentication: the owner must supply
    the approved official file. IPv6 entries are ignored and never authorized.
    """
    def __init__(self, path):
        with Path(path).open('rb') as source:
            raw = source.read(MAX_PREFIX_BYTES + 1)
        if len(raw) > MAX_PREFIX_BYTES:
            raise ValueError('Google prefix file exceeds byte bound')
        try:
            document = json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError('Invalid Google prefix JSON') from None
        if not isinstance(document, dict) or not isinstance(document.get('prefixes'), list):
            raise ValueError('Google prefix JSON must contain a prefix list')
        entries = document['prefixes']
        if len(entries) > MAX_PREFIX_ENTRIES:
            raise ValueError('Google prefix list exceeds entry bound')
        networks = set()
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError('Invalid Google prefix entry')
            if 'ipv4Prefix' not in entry:
                if 'ipv6Prefix' in entry and isinstance(entry['ipv6Prefix'], str):
                    continue
                raise ValueError('Unrecognized Google prefix entry')
            value = entry['ipv4Prefix']
            if not isinstance(value, str):
                raise ValueError('IPv4 prefix must be a string')
            try:
                network = ipaddress.ip_network(value, strict=True)
            except ValueError:
                raise ValueError('Invalid canonical IPv4 prefix') from None
            if (not isinstance(network, ipaddress.IPv4Network) or not 8 <= network.prefixlen <= 32
                    or not network.is_global
                    or any(network.overlaps(blocked) for blocked in _NON_PUBLIC)):
                raise ValueError('Refusing a non-public or overly broad IPv4 prefix')
            networks.add(network)
        if not networks:
            raise ValueError('No valid Google IPv4 prefixes')
        self.networks = tuple(sorted(networks, key=lambda item: (int(item.network_address), item.prefixlen)))
        self.sha256 = hashlib.sha256(raw).hexdigest()

    def __len__(self):
        return len(self.networks)

    def allows(self, ip):
        try:
            address = ipaddress.ip_address(ip)
        except (ValueError, TypeError):
            return False
        return isinstance(address, ipaddress.IPv4Address) and any(address in network for network in self.networks)
