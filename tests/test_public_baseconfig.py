"""Offline validation and exact local routing; synthetic data, no downloads."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import public_baseconfig as p
from bootstrap_replay import BootstrapReplay
from bootstrap_service import _choose


def body(**extra):
    value = {'applications': [{'app_id': 'local-test'}], 'enabled_app_ids': ['local-test'],
             's3_api_key': 'synthetic-test-value',
             'remote_control_app_config': {'synthetic_test_only': True}}
    value.update(extra)
    return b")]}'\n" + json.dumps(value).encode()


class PublicConfigTests(unittest.TestCase):
    def test_report_excludes_values_and_only_marks_key_presence(self):
        report = p.validate(body(s3_api_key='synthetic-test-value'))
        self.assertTrue(report['s3_key_field_present'])
        self.assertNotIn('synthetic-test-value', json.dumps(report))
        self.assertFalse(report['device_acceptance_verified'])

    def test_rejects_missing_prefix_truncation_duplicate_and_nonstandard_json(self):
        for value in (b'{}', b")]}'{", b")]}'{\"applications\":[],\"applications\":[]}",
                      b")]}'{\"applications\":NaN}"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                p.validate(value)

    def test_rejects_empty_or_malformed_app_configuration(self):
        for changes in ({'applications': [], 'enabled_app_ids': []},
                        {'applications': ['invalid']}, {'enabled_app_ids': [5]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                p.validate(body(**changes))

    def test_size_is_bounded_before_json_parse(self):
        with patch.object(p, 'MAX_BYTES', 12), self.assertRaises(ValueError):
            p.validate(body())

    def test_installed_cache_hash_is_checked_before_replay(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, target = root / 'candidate', root / 'public_baseconfig.body.bin'
            source.write_bytes(body())
            p.install(source, target)
            self.assertEqual(p.load(target), source.read_bytes())
            target.write_bytes(body(s3_api_key='different-synthetic-value'))
            with self.assertRaises(ValueError):
                p.load(target)

    def test_app_list_only_cannot_replace_voice_bootstrap_configuration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, target = root / 'candidate', root / 'public_baseconfig.body.bin'
            for changes in ({'s3_api_key': None}, {'remote_control_app_config': None}):
                source.write_bytes(body(**changes))
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    p.install(source, target)
                self.assertFalse(target.exists())

    def test_only_exact_public_endpoint_get_and_empty_request_are_served(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, target = root / 'candidate', root / 'public_baseconfig.body.bin'
            expected = body(s3_api_key='synthetic-test-value')
            source.write_bytes(expected)
            p.install(source, target)
            from bootstrap_fixtures import empty_routes
            replay = BootstrapReplay(empty_routes(root),baseconfig_path=target)
            response = _choose(replay, p.HOST, 'GET', p.PATH + '?ignored=private', '', b'')
            self.assertEqual((response.status, response.body), (200, expected))
            self.assertNotIn('synthetic-test-value', repr(response))
            for host, method, path, data in (
                    (p.HOST + '.attacker.example', 'GET', p.PATH, b''),
                    (p.HOST, 'POST', p.PATH, b''),
                    (p.HOST, 'GET', p.PATH + '/other', b''),
                    (p.HOST, 'GET', p.PATH, b'unexpected')):
                with self.subTest(host=host, method=method, path=path):
                    self.assertEqual(_choose(replay, host, method, path, '', data).status, 503)

    def test_local_s3_preparation_preserves_every_other_public_field(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, target = root / 'candidate', root / 'public_baseconfig.body.bin'
            original = json.loads(body()[4:])
            del original['s3_api_key']
            original['configuration'] = {'synthetic_test_only': {'preserve': [1, 2, 3]}}
            raw = b")]}'\n" + json.dumps(original).encode()
            source.write_bytes(raw)
            report = p.prepare_local_s3(source, target)
            derived = json.loads(p.load(target)[4:])
            self.assertTrue(derived.pop('s3_api_key').startswith('local-mini-s3-'))
            self.assertEqual(derived, original)
            self.assertEqual(report['local_overrides'], ['s3_api_key'])
            self.assertEqual(report['source_sha256'], p.validate(raw)['sha256'])
            self.assertFalse(report['google_upstream_required'])


if __name__ == '__main__':
    unittest.main()
