import gzip
import json
from pathlib import Path
import tempfile
import unittest

import registration_capture_data as capture


def pb(number, value):
    assert len(value) < 128
    return bytes([number * 8 + 2, len(value)]) + value


PRIVATE = b'owner-private-device-id'
BODY = pb(1, pb(1, PRIVATE) + pb(5, b'opaque-private-setting')) + pb(4, b'opaque')
HEADERS = [('content-type', 'application/protobuf'), (':status', '200'),
           ('authorization', 'must-not-be-saved'), ('set-cookie', 'private-cookie')]


class CaptureTests(unittest.TestCase):
    def test_identity_roundtrip_and_private_repr(self):
        with tempfile.TemporaryDirectory() as directory:
            metadata = capture.save_response(directory, BODY, HEADERS)
            response = capture.load_response(directory)
            self.assertEqual(response.body, BODY)
            self.assertEqual(response.status, 200)
            self.assertEqual(response.trailers, [])
            self.assertEqual(response.request_method, 'POST')
            self.assertNotIn(PRIVATE.decode(), repr(response))
            self.assertNotIn(PRIVATE.decode(), json.dumps(metadata))
            text = (Path(directory) / capture.META_NAME).read_text()
            for secret in ('private-device', 'private-setting', 'must-not', 'cookie'):
                self.assertNotIn(secret, text)

    def test_gzip_preserved_exactly(self):
        body = gzip.compress(BODY)
        with tempfile.TemporaryDirectory() as directory:
            capture.save_response(directory, body, HEADERS + [('content-encoding', 'gzip')])
            result = capture.load_response(directory)
            self.assertEqual(result.body, body)
            self.assertIn(('content-encoding', 'gzip'), result.headers)

    def test_invalid_shape_and_failure_not_saved(self):
        invalid = [b'', pb(2, b'x'), pb(1, b''), pb(1, pb(1, b'')),
                   pb(1, b'\x08\x01'), BODY + pb(1, pb(1, b'other')), b'\x0a\x7f']
        with tempfile.TemporaryDirectory() as directory:
            for body in invalid:
                with self.subTest(body_length=len(body)), self.assertRaises(ValueError):
                    capture.save_response(directory, body, HEADERS)
            with self.assertRaises(ValueError):
                capture.save_response(directory, BODY, [('content-type', 'application/protobuf'),
                                                        (':status', '503')])
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_hash_and_metadata_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            capture.save_response(directory, BODY, HEADERS)
            (Path(directory) / capture.BODY_NAME).write_bytes(BODY + pb(9, b'x'))
            with self.assertRaises(ValueError):
                capture.load_response(directory)

    def test_bounds_and_gzip_bomb(self):
        for body, encoding in [(b'x' * (capture.MAX_BYTES + 1), ''),
                               (gzip.compress(b'x' * (capture.MAX_BYTES + 1)), 'gzip'),
                               (gzip.compress(BODY)[:-2], 'gzip')]:
            with self.subTest(encoding=encoding), self.assertRaisesRegex(ValueError, '^invalid registration'):
                capture.validate_response(body, encoding)

    def test_wrong_content_type(self):
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ValueError):
            capture.save_response(directory, BODY, [('content-type', 'text/plain')])

    def test_rejected_save_preserves_existing_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            capture.save_response(directory, BODY, {'content-type': 'application/protobuf'})
            before = {p.name: p.read_bytes() for p in Path(directory).iterdir()}
            with self.assertRaises(ValueError):
                capture.save_response(directory, pb(1, b''),
                                      {'content-type': 'application/protobuf'})
            self.assertEqual(before, {p.name: p.read_bytes() for p in Path(directory).iterdir()})
            self.assertEqual(set(before), {capture.BODY_NAME, capture.META_NAME})


if __name__ == '__main__':
    unittest.main()
