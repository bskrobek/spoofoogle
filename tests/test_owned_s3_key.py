"""Synthetic header extraction/config tests; no real credentials or network."""
import json
import unittest
import owned_s3_key as s
from test_public_baseconfig import body


class OwnedKeyTests(unittest.TestCase):
    def test_only_s3_key_header_is_selected_for_known_rpc(self):
        fake='synthetic-test-key-'+'x'*32
        headers={':path':s.RPC,'x-goog-api-key':fake,'authorization':'do-not-use-this'}
        self.assertEqual(s.header_key(headers),fake)
        self.assertEqual(s.header_key(headers.items()),fake)
        headers[':path']='/unrelated'
        self.assertIsNone(s.header_key(headers))

    def test_duplicate_or_unexpected_values_are_rejected(self):
        with self.assertRaises(ValueError):
            s.header_key([(':path',s.RPC),('x-goog-api-key','x'*40),('x-goog-api-key','y'*40)])
        with self.assertRaises(ValueError):
            s.header_key({':path':s.RPC,'x-goog-api-key':'short'})

    def test_public_config_is_preserved_except_the_protocol_key(self):
        original=body(configuration={'synthetic':'preserve'})
        derived=json.loads(s.prepare(original,'synthetic-test-key-'+'x'*32)[4:])
        expected=json.loads(original[4:])
        self.assertEqual(derived.pop('s3_api_key'),'synthetic-test-key-'+'x'*32)
        expected.pop('s3_api_key')
        self.assertEqual(derived,expected)


if __name__=='__main__':
    unittest.main()
