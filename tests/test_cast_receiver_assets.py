import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from cast_receiver_assets import CastAssets
from bootstrap_replay import BootstrapReplay


class CastAssetTests(unittest.TestCase):
    def test_hash_checked_exact_static_route_and_unknown_routes_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            body=b'<html>Local test</html>'
            digest=hashlib.sha256(body).hexdigest()
            path='/cast/sdk/default_receiver/1.0/app.html'
            (root/(digest+'.bin')).write_bytes(body)
            (root/'manifest.json').write_text(json.dumps({'assets':{path:{'source':'https://www.gstatic.com'+path,
                'file':digest+'.bin','sha256':digest,'length':len(body),'content_type':'text/html'}}}))
            from bootstrap_fixtures import empty_routes
            replay=BootstrapReplay(empty_routes(root),cast_assets_directory=root)
            self.assertEqual(replay.match_response('www.gstatic.com',path,b'').body,body)
            self.assertIsNone(replay.match_response('other.example',path,b''))
            self.assertIsNone(replay.match_response('www.gstatic.com','/unknown',b''))
            (root/(digest+'.bin')).write_bytes(b'changed')
            with self.assertRaises(ValueError): CastAssets(root)
