import tempfile,unittest
from pathlib import Path
from audit_release import audit
from audit_fixture_privacy import fixture_problems

class ReleasePrivacyTests(unittest.TestCase):
 def test_factory_mac_is_flagged_but_synthetic_mac_is_allowed(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'app').mkdir();source=root/'app/device_manager.py'
   source.write_text("ADDRESS = '"+':'.join(('10','20','30','40','50','60'))+"'\n")
   self.assertIn('non_synthetic_mac',{p['reason'] for p in audit(root)['problems']})
   source.write_text("ADDRESS = '02:00:00:00:00:01'\n")
   self.assertNotIn('non_synthetic_mac',{p['reason'] for p in audit(root)['problems']})
 def fixture(self,root,body):
  folder=Path(root)/'app/assets';folder.mkdir(parents=True,exist_ok=True)
  (folder/'control_config.grpc').write_bytes(b'\0'+len(body).to_bytes(4,'big')+body)
 def test_hashed_original_identifier_is_not_accepted_as_anonymous(self):
  with tempfile.TemporaryDirectory() as d:
   value=b'a'*32;self.fixture(d,b'\x0a'+bytes([len(value)])+value)
   self.assertIn('fixture_nonconstant_identifier',{p['reason'] for p in fixture_problems(d)})
 def test_fixed_identifiers_are_allowed(self):
  with tempfile.TemporaryDirectory() as d:
   value=b'00000000000040008000000000000001';self.fixture(d,b'\x0a'+bytes([len(value)])+value)
   self.assertEqual(fixture_problems(d),[])
 def test_existing_public_fixtures_pass_metadata_checks(self):
  self.assertEqual(fixture_problems(Path(__file__).resolve().parents[1]),[])
