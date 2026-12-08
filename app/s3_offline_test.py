"""Offline, in-memory transport tests; no socket/device/API/Whisper used."""
import unittest
from unittest.mock import patch
import tempfile
import json
from pathlib import Path
from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import ResponseReceived, TrailersReceived, DataReceived, StreamEnded
from h2.settings import SettingCodes
from s3_offline import OfflineS3, GrpcReader


def varint(v):
    out = bytearray()
    while v >= 128:
        out.append((v & 127) | 128)
        v >>= 7
    out.append(v)
    return bytes(out)


def pb(n, value):
    return varint(n * 8 + 2) + varint(len(value)) + value


def grpc(body):
    return b'\0' + len(body).to_bytes(4, 'big') + body


def frame(stream, kind, payload):
    return len(payload).to_bytes(3, 'big') + bytes([kind, 0]) + stream.to_bytes(4, 'big') + payload


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.calls, self.now = [], 100.0
        self.reply = grpc(b'\x08\x01')
        def callback(request, output, stream, sequence):
            self.calls.append((request, stream, sequence))
            output.sendall(frame(stream, 0, self.reply))
            output.sendall(frame(stream, 1, b''))
        self.server = OfflineS3(b'', callback, clock=lambda: self.now,
                                start_worker=lambda fn: fn())
        self.client = H2Connection(config=H2Configuration(client_side=True,
                                                        header_encoding='utf-8'))
        self.client.initiate_connection()
        self.exchange()

    def exchange(self):
        events = []
        for _ in range(4):
            outgoing = self.client.data_to_send()
            if outgoing:
                self.server.receive_local(outgoing)
            self.server.tick()
            incoming = self.server.local.data_to_send()
            if incoming:
                received = self.client.receive_data(incoming)
                events.extend(received)
                for event in received:
                    if isinstance(event, DataReceived):
                        self.client.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
        return events

    def request(self, stream=1):
        self.client.send_headers(stream, [(':method', 'POST'), (':scheme', 'https'),
            (':authority', 'offline.invalid'), (':path', '/speech.s3.S3Bidi')])
        return self.exchange()

    def audio(self, stream=1, end=False):
        body = grpc(pb(62724734, b'')) + grpc(pb(293101, pb(1, b'FLAC-TEST')))
        self.client.send_data(stream, body, end_stream=end)
        return self.exchange()

    def test_headers_only_no_google_template(self):
        events = self.request()
        response = next(e for e in events if isinstance(e, ResponseReceived))
        self.assertEqual(dict(response.headers)[':status'], '200')
        self.assertFalse(any(isinstance(e, DataReceived) for e in events))
        self.assertFalse(self.calls)

    def test_fragmented_grpc_silence_and_second_turn(self):
        self.request()
        raw = grpc(pb(62724734, b'')) + grpc(pb(293101, pb(1, b'FLAC-TEST')))
        for value in raw:
            self.client.send_data(1, bytes([value]))
            self.exchange()
        self.now += 0.81
        events = self.exchange()
        self.assertEqual(len(self.calls), 1)
        request, stream, sequence = self.calls[0]
        self.assertEqual(stream, 1)
        self.assertEqual(len(GrpcReader().feed(request[9:])), 1)
        self.assertTrue(any(isinstance(e, TrailersReceived) for e in events))
        self.client.end_stream(1)
        self.exchange()
        self.request(3)
        self.audio(3, end=True)
        self.assertEqual([c[1] for c in self.calls], [1, 3])

    def test_no_wake_does_not_invoke_callback(self):
        self.request()
        self.client.send_data(1, grpc(pb(293101, pb(1, b'audio'))), end_stream=True)
        events = self.exchange()
        self.assertFalse(self.calls)
        self.assertTrue(any(isinstance(e, StreamEnded) for e in events))

    def test_boot_control_streams_end_ok_then_voice_stream9(self):
        # Transport-only model of observed native startup RPC stream ordering.
        # No production callback, fixture or physical Mini is involved.
        for stream, body in [(1, b''), (3, grpc(b'')),
                             (5, grpc(pb(100, b'metadata'))),
                             (7, grpc(pb(101, b'config')))]:
            self.request(stream)
            if body:
                self.client.send_data(stream, body, end_stream=True)
            else:
                self.client.end_stream(stream)
            events = self.exchange()
            trailers = [e for e in events if isinstance(e, TrailersReceived)]
            self.assertEqual(len(trailers), 1)
            self.assertEqual(dict(trailers[0].headers)['grpc-status'], '0')
            self.assertFalse(self.calls)
            self.assertNotIn(stream, self.server.turns)
        self.request(9)
        self.audio(9, end=True)
        self.assertEqual([c[1] for c in self.calls], [9])

    def test_reset_discards_capture(self):
        self.request()
        self.audio()
        self.client.reset_stream(1)
        self.exchange()
        self.now += 2
        self.exchange()
        self.assertFalse(self.calls)

    def test_response_flow_control_preserves_trailers_order(self):
        self.client.update_settings({SettingCodes.INITIAL_WINDOW_SIZE: 32})
        self.exchange()
        self.reply = grpc(pb(1, b'x' * 100_000))
        self.request()
        events = self.audio(end=True)
        for _ in range(2000):
            if any(isinstance(e, StreamEnded) for e in events):
                break
            events += self.exchange()
        received = b''.join(e.data for e in events if isinstance(e, DataReceived))
        self.assertEqual(received, self.reply)
        self.assertEqual(dict(next(e for e in events if isinstance(e, TrailersReceived)).headers)['grpc-status'], '0')

    def test_incomplete_grpc_is_error(self):
        self.request()
        self.client.send_data(1, b'\0\0\0\0\x05x', end_stream=True)
        events = self.exchange()
        self.assertEqual(dict(next(e for e in events if isinstance(e, TrailersReceived)).headers)['grpc-status'], '3')

    def test_client_protobuf_end_finishes_control_without_http_end(self):
        self.request()
        self.client.send_data(1, grpc(b'\x18\x01'))
        events = self.exchange()
        self.assertFalse(self.calls)
        self.assertEqual(dict(next(e for e in events if isinstance(e, TrailersReceived)).headers)['grpc-status'], '0')

    def test_client_protobuf_end_finishes_voice_without_http_end(self):
        self.request()
        self.audio()
        self.client.send_data(1, grpc(b'\x18\x01'))
        self.exchange()
        self.assertEqual(len(self.calls), 1)

    def test_optin_config_only_after_completed_voice_with_bounded_end(self):
        config = grpc(b'\x28\x02' + pb(250816231, pb(1, b'config')))
        self.server.control_config = config
        # First initial request must remain open, even with no wake for a while.
        self.request()
        self.client.send_data(1, grpc(pb(116159442, pb(3, b'metadata'))))
        events = self.exchange()
        self.now += 10
        events += self.exchange()
        self.assertFalse(any(isinstance(e, StreamEnded) for e in events))
        self.assertFalse(any(isinstance(e, DataReceived) for e in events))
        self.audio(end=True)
        self.assertEqual(len(self.calls), 1)
        self.request(3)
        self.client.send_data(3, grpc(pb(116159442, pb(3, b'metadata'))))
        events = self.exchange()
        data = b''.join(e.data for e in events if isinstance(e, DataReceived))
        messages = GrpcReader().feed(data)
        self.assertEqual(len(messages), 3)
        self.assertEqual(messages[2][0], config)
        self.assertFalse(any(isinstance(e, StreamEnded) for e in events))
        self.now += 3.01
        events = self.exchange()
        self.assertTrue(any(isinstance(e, StreamEnded) for e in events))
        self.assertEqual(len(self.calls), 1)

    def test_followup_continuation_audio_cannot_extend_five_second_bound(self):
        self.server.control_config = grpc(pb(250816231, b''))
        self.request()
        self.audio(end=True)
        self.request(3)
        self.client.send_data(3, grpc(pb(116159442, b'')))
        self.exchange()
        events = []
        for _ in range(6):
            self.now += 1
            self.client.send_data(3, grpc(pb(293101, pb(1, b'continuation'))))
            events += self.exchange()
        self.assertTrue(any(isinstance(e, StreamEnded) for e in events))
        self.assertEqual(len(self.calls), 1)

    def test_short_control_bound_closes_ongoing_continuation_without_llm(self):
        self.server.control_config = grpc(pb(250816231, b''))
        self.server.control_max_duration = 0.5
        self.request()
        self.audio(end=True)
        self.request(3)
        self.client.send_data(3, grpc(pb(116159442, b'')))
        self.exchange()
        events = []
        for _ in range(6):
            self.now += 0.1
            self.client.send_data(3, grpc(pb(293101, pb(1, b'continuation'))))
            events += self.exchange()
        self.assertTrue(any(isinstance(e, StreamEnded) for e in events))
        self.assertEqual(len(self.calls), 1)

    def test_fresh_wake_before_short_control_deadline_remains_voice(self):
        self.server.control_config = grpc(pb(250816231, b''))
        self.server.control_max_duration = 0.5
        self.request()
        self.audio(end=True)
        self.request(3)
        self.client.send_data(3, grpc(pb(116159442, b'')))
        self.exchange()
        self.now += 0.25
        self.audio(3)
        self.now += 0.35
        events = self.exchange()
        self.assertFalse(any(isinstance(e, StreamEnded) for e in events))
        self.assertEqual(len(self.calls), 1)
        self.client.end_stream(3)
        self.exchange()
        self.assertEqual([c[1] for c in self.calls], [1, 3])

    def test_control_max_duration_configuration_is_bounded(self):
        self.assertEqual(OfflineS3(b'', lambda *a: None).control_max_duration, 5)
        self.assertEqual(OfflineS3(b'', lambda *a: None, control_max_duration=0).control_max_duration, 0.1)
        self.assertEqual(OfflineS3(b'', lambda *a: None, control_max_duration=30).control_max_duration, 5)

    def test_structural_debug_omits_raw_context_and_headers(self):
        with tempfile.TemporaryDirectory() as folder:
            self.server.debug_dir = Path(folder)
            self.request()
            self.client.send_data(1, grpc(pb(116159442, pb(3, b'Bearer secret-token'))))
            self.exchange()
            paths = list(Path(folder).glob('s3_control_*.json'))
            self.assertEqual(len(paths), 1)
            raw = paths[0].read_text(encoding='utf-8')
            self.assertNotIn('secret-token', raw)
            self.assertNotIn('offline.invalid', raw)
            self.assertEqual(json.loads(raw)['stream'], 1)

    def install_continuation(self):
        self.continuations = []
        def callback(request, output, stream, sequence):
            self.continuations.append((request, stream, sequence))
            output.sendall(frame(stream, 0, grpc(b'\x08\x01')))
            output.sendall(frame(stream, 1, b''))
        self.server.on_continuation = callback
        self.server.control_config = grpc(pb(250816231, b''))

    def start_followup(self):
        self.request()
        self.audio(end=True)
        self.request(3)
        self.client.send_data(3, grpc(pb(116159442, b'')))
        return self.exchange()

    def test_continuation_audio_uses_separate_callback_after_bootstrap(self):
        self.install_continuation()
        events = self.start_followup()
        self.assertTrue(any(isinstance(e, DataReceived) for e in events))
        payload = grpc(pb(293101, pb(1, b'followup-audio')))
        self.client.send_data(3, payload, end_stream=True)
        self.exchange()
        self.assertEqual([c[1] for c in self.calls], [1])
        self.assertEqual([c[1] for c in self.continuations], [3])
        self.assertEqual(self.continuations[0][0][9:], payload)

    def test_initial_nonwake_audio_ignored_even_with_continuation_handler(self):
        self.install_continuation()
        self.request()
        self.client.send_data(1, grpc(pb(293101, pb(1, b'initial-audio'))), end_stream=True)
        self.exchange()
        self.assertFalse(self.calls)
        self.assertFalse(self.continuations)

    def test_fresh_wake_in_followup_uses_normal_callback(self):
        self.install_continuation()
        self.start_followup()
        self.client.send_data(3, grpc(pb(293101, pb(1, b'prior-silence'))))
        self.exchange()
        self.audio(3, end=True)
        self.assertEqual([c[1] for c in self.calls], [1, 3])
        self.assertFalse(self.continuations)

    def test_continuation_capture_survives_short_control_deadline(self):
        self.install_continuation()
        # Isolate the capture limit from the independently configurable silence limit.
        configured = {**self.server.endpoint_settings, 'followup_idle_seconds': 10}
        loader = patch('s3_offline.load_speech_preferences', return_value=configured)
        loader.start(); self.addCleanup(loader.stop)
        self.server.control_max_duration = 0.5
        self.start_followup()
        events = []
        for _ in range(9):
            self.now += 0.6
            self.client.send_data(3, grpc(pb(293101, pb(1, b'silence'))))
            events += self.exchange()
        self.assertFalse(any(isinstance(e, StreamEnded) for e in events))
        self.assertFalse(self.continuations)
        self.now += 0.6
        self.client.send_data(3, grpc(pb(293101, pb(1, b'silence'))))
        self.exchange()
        self.assertEqual([c[1] for c in self.continuations], [3])

    def test_configured_followup_silence_limit_ends_before_capture_limit(self):
        self.install_continuation()
        configured = {**self.server.endpoint_settings, 'followup_idle_seconds': 3}
        loader = patch('s3_offline.load_speech_preferences', return_value=configured)
        loader.start(); self.addCleanup(loader.stop)
        self.start_followup()
        events = []
        for _ in range(7):
            self.now += 0.6
            self.client.send_data(3, grpc(pb(293101, pb(1, b'silence'))))
            events += self.exchange()
        self.assertTrue(any(isinstance(e, StreamEnded) for e in events))
        self.assertEqual([call[1] for call in self.continuations], [3])

    def test_reset_drops_queued_continuation_callback(self):
        self.install_continuation()
        self.start_followup()
        queued = []
        self.server.start_worker = queued.append
        self.client.send_data(3, grpc(pb(293101, pb(1, b'followup'))), end_stream=True)
        self.exchange()
        self.assertEqual(len(queued), 1)
        self.client.reset_stream(3)
        self.exchange()
        queued[0]()
        self.exchange()
        self.assertFalse(self.continuations)


if __name__ == '__main__':
    unittest.main()
