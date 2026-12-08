"""Owned-capture structure plus in-memory H2 tests; no network or device."""
from collections import defaultdict
import unittest

from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import DataReceived, ResponseReceived, TrailersReceived, StreamEnded
from s3_bootstrap_control import matches_request, make_ack, _bytes, _integer, _grpc
from s3_offline import OfflineS3, GrpcReader, fields


def synthetic_requests():
    return [_bytes(2, _bytes(6, _bytes(1,
        _bytes(1, bytes([index])*32) + _bytes(2, bytes([index+1])*15)
        + _integer(3, 1) + _integer(4, 1)))) for index in range(6)]


class ControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.requests = synthetic_requests()

    def test_six_synthetic_identifiers_match_observed_structure(self):
        self.assertEqual(len(self.requests), 6)
        self.assertTrue(all(matches_request(value) for value in self.requests))

    def test_unknown_shape_flags_or_truncated_message_do_not_match(self):
        for value in (b'', self.requests[0][:-1], b'unknown',
                      _bytes(2, _bytes(6, _bytes(1, _bytes(1, b'a' * 32) +
                         _bytes(2, b'b' * 15) + _integer(3, 0) + _integer(4, 1))))):
            self.assertFalse(matches_request(value))
            self.assertIsNone(make_ack(value))

    def test_fresh_local_ids_response_shape_and_sequence(self):
        identifiers = set()
        for _ in range(10):
            messages, sequence = make_ack(self.requests[0], 12)
            parsed = GrpcReader().feed(b''.join(messages))
            self.assertEqual(sequence, 14)
            self.assertEqual(parsed[0][1][0], (5, 0, 12))
            inner = fields(next(v for n, w, v in parsed[0][1] if n == 119658398))
            self.assertEqual([(n, w) for n, w, v in inner], [(1, 2), (2, 2), (3, 2)])
            self.assertEqual(len(inner[0][2]), 47)
            self.assertEqual(inner[1][2], b'')
            trace = fields(inner[2][2])
            self.assertEqual(len(trace[0][2]), 23)
            self.assertEqual(trace[1], (2, 0, 1))
            for identifier in (inner[0][2], trace[0][2]):
                self.assertTrue(identifier.startswith(b'local-'))
                self.assertNotIn(identifier, identifiers, 'A generated local identifier was reused')
                identifiers.add(identifier)
            self.assertEqual(parsed[1][1], [(1, 0, 1), (5, 0, 13)])

    def roundtrip(self, enabled):
        called = []
        server = OfflineS3(b'', lambda *args: called.append(True), bootstrap_control_ack=enabled)
        client = H2Connection(config=H2Configuration(client_side=True, header_encoding='utf-8'))
        client.initiate_connection()
        client.send_headers(1, [(':method', 'POST'), (':scheme', 'https'),
            (':authority', 'assistant-s3-pa.googleapis.com'),
            (':path', '/speech.s3.S3StubbyClientConnectorService/S3Bidi')])
        request = (_grpc(_bytes(1, b'initial-metadata'))
            + _grpc(_bytes(119658397, self.requests[0])) + _grpc(_integer(3, 1)))
        client.send_data(1, request, end_stream=True)
        server.receive_local(client.data_to_send())
        server.tick()
        events = client.receive_data(server.local.data_to_send())
        self.assertFalse(called)
        self.assertFalse(server.voice_completed)
        self.assertEqual(dict(next(e.headers for e in events if isinstance(e, ResponseReceived)))[':status'], '200')
        self.assertEqual(dict(next(e.headers for e in events if isinstance(e, TrailersReceived)))['grpc-status'], '0')
        self.assertTrue(any(isinstance(e, StreamEnded) for e in events))
        return GrpcReader().feed(b''.join(e.data for e in events if isinstance(e, DataReceived)))

    def test_initial_control_ack_works_before_any_voice_h2_roundtrip(self):
        messages = self.roundtrip(True)
        self.assertEqual(len(messages), 2)
        self.assertIn(119658398, [n for n, w, v in messages[0][1]])
        self.assertNotIn(250816231, [n for raw, parsed in messages for n, w, v in parsed])

    def test_disabled_default_preserves_old_control_end_without_ack(self):
        messages = self.roundtrip(False)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0][1], [(1, 0, 1)])


if __name__ == '__main__':
    unittest.main(verbosity=2)
