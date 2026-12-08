"""Offline fixture integrity/routing checks; no TLS, sockets or playback."""
import gzip
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from bootstrap_replay import BootstrapReplay, request_profile
from bootstrap_fixtures import bootstrap_tree
from s3_offline import _grpc, _vi


class BootstrapReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory(prefix='synthetic-bootstrap-')
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.output=bootstrap_tree(Path(cls.temporary.name))
        cls.manifest = json.loads((cls.output / 'manifest.json').read_text(encoding='utf-8'))
        cls.replay = BootstrapReplay(cls.output)

    @classmethod
    def request_body(cls,entry):
        directory = cls.output.parent / 'assets' / 'test_request_shapes'
        index = json.loads((directory / 'index.json').read_text())
        key = entry['request_source_file'] + '#' + str(entry['stream'])
        return (directory / index[key]).read_bytes()

    def test_six_fixtures_five_endpoints_match_and_preserve_exact_raw_bytes(self):
        self.assertEqual(len(self.manifest['fixtures']), 6)
        for entry in self.manifest['fixtures']:
            with self.subTest(route=entry['route_id']):
                request = self.request_body(entry) if entry['path'].endswith('/Get') else b''
                response = self.replay.match_response(entry['host'], entry['path'], request)
                self.assertIsNotNone(response)
                self.assertEqual(response.status, 200)
                self.assertEqual(response.route_id, entry['route_id'])
                self.assertEqual(response.request_method, entry['method'])
                self.assertTrue(response.body == (self.output / entry['body_file']).read_bytes(),
                                'Synthetic fixture bytes changed')
                headers = dict(response.headers)
                self.assertEqual(int(headers['content-length']), len(response.body))
                self.assertTrue(set(headers).issubset({'content-type', 'content-encoding', 'content-length'}))
                expected_trailers = [('grpc-status', '0')] if entry['content_type'].startswith('application/grpc') else []
                self.assertEqual(response.trailers, expected_trailers)
                self.assertNotIn('body=', repr(response))

    def test_27_synthetic_get_requests_select_their_own_response_group(self):
        observations = 0
        for entry in self.manifest['candidates']:
            if not entry['path'].endswith('/Get'):
                continue
            response = self.replay.match_response(entry['host'], entry['path'], self.request_body(entry))
            self.assertIsNotNone(response)
            self.assertEqual(len(response.body), entry['length'])
            observations += 1
        self.assertEqual(observations, 27)
        self.assertTrue(self.manifest['get_routing']['unique_in_captures'])
        self.assertFalse(self.manifest['get_routing']['ambiguous_profiles'])

    def test_unknown_endpoint_and_unknown_or_truncated_get_profile_are_not_replayed(self):
        self.assertIsNone(self.replay.match_response('assistant-s3-pa.googleapis.com', '/speech.s3.S3Bidi', b''))
        self.assertIsNone(self.replay.match_response('homeplatformmesh-pa.googleapis.com', '/unknown', b''))
        host = 'lycraservice-pa.googleapis.com'
        path = '/nest.cloud.platform.lycra.LycraService/Get'
        self.assertIsNone(self.replay.match_response(host, path, b''))
        self.assertIsNone(self.replay.match_response(host, path, b'\x00\x00'))
        self.assertIsNone(self.replay.match_response(host, path, _grpc(_vi(999 << 3) + b'\x01')))

    def test_query_is_ignored_and_returned_header_lists_are_independent(self):
        path = '/experimentsandconfigs/v1/getExperimentsAndConfigs'
        first = self.replay.match_response('www.googleapis.com', path + '?token=never-logged', b'')
        second = self.replay.match_response('www.googleapis.com:443', path, b'')
        self.assertIsNotNone(first)
        self.assertTrue(first.body == second.body, 'Query must not change endpoint lookup')
        first.headers.append(('test-only', 'changed'))
        self.assertNotIn(('test-only', 'changed'), second.headers)

    def test_gzip_play_response_is_preserved_and_crc_valid(self):
        response = self.replay.match_response('play.googleapis.com', '/log', b'')
        self.assertEqual(dict(response.headers)['content-encoding'], 'gzip')
        decoded = gzip.decompress(response.body)
        self.assertGreater(len(decoded), 0)
        self.assertTrue(response.body.startswith(b'\x1f\x8b'))

    def test_fixture_sha_mismatch_is_rejected_without_network_fallback(self):
        with tempfile.TemporaryDirectory(prefix='bootstrap-replay-unit-') as folder:
            directory = Path(folder)
            shutil.copyfile(self.output / 'manifest.json', directory / 'manifest.json')
            for entry in self.manifest['fixtures']:
                shutil.copyfile(self.output / entry['body_file'], directory / entry['body_file'])
            first = self.manifest['fixtures'][0]
            (directory / first['body_file']).write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError, 'length or SHA256 mismatch'):
                BootstrapReplay(directory)

    def test_incomplete_fixture_metadata_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='bootstrap-replay-unit-') as folder:
            directory = Path(folder)
            manifest = json.loads(json.dumps(self.manifest))
            manifest['fixtures'][0]['completeness'] = 'incomplete'
            (directory / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'incomplete or unsuccessful'):
                BootstrapReplay(directory)

    def test_profile_excludes_leaf_values_and_lengths(self):
        def request(value):
            return _grpc(_vi((9 << 3) | 2) + _vi(len(value)) + value)
        self.assertEqual(request_profile(request(b'alpha')),
                         request_profile(request(b'longer-private-value')))


if __name__ == '__main__':
    unittest.main(verbosity=2)
