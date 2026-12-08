from datetime import datetime,timedelta,timezone
from pathlib import Path
import json,tempfile,unittest
from unittest.mock import patch
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from setup_tls import import_bundle,ensure,audit,destinations,TLSSetupError,prepare_request,cached_audit

def bundle(expired=False):
    now=datetime.now(timezone.utc);issuer=ec.generate_private_key(ec.SECP256R1());leaf=ec.generate_private_key(ec.SECP256R1())
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Synthetic unit-test issuer')])
    parent=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(issuer.public_key()).serial_number(1)
        .not_valid_before(now-timedelta(days=2)).not_valid_after(now+timedelta(days=400))
        .add_extension(x509.BasicConstraints(ca=True,path_length=None),critical=True).sign(issuer,hashes.SHA256()))
    child=(x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'*.googleapis.com')]))
        .issuer_name(name).public_key(leaf.public_key()).serial_number(2).not_valid_before(now-timedelta(days=2))
        .not_valid_after(now-timedelta(days=1) if expired else now+timedelta(days=200))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName('*.googleapis.com')]),critical=False).sign(issuer,hashes.SHA256()))
    def private(key):return key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode()
    return {'chain_pem':(child.public_bytes(serialization.Encoding.PEM)+parent.public_bytes(serialization.Encoding.PEM)).decode(),'leaf_key_pem':private(leaf),'issuer_key_pem':private(issuer)}

class TLSSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'app';self.root.mkdir()
    def test_missing_bundle_is_actionable_without_generating_a_fake_ca(self):
        with self.assertRaises(TLSSetupError) as caught:ensure(self.root)
        self.assertEqual(caught.exception.code,'tls_bundle_required')
        self.assertFalse((self.root/'assets/certs/leaf_googleapis.key.pem').exists())
    def test_import_generates_all_hosts_once_and_does_not_claim_device_trust(self):
        result=import_bundle(bundle(),self.root)
        self.assertTrue(result['ready']);self.assertFalse(result['device_trust_verified'])
        self.assertTrue(all(path.exists() for path in destinations(self.root).values()))
        before={str(p):p.read_bytes() for p in destinations(self.root).values()}
        self.assertEqual(ensure(self.root)['prepared_hosts'],[])
        self.assertEqual(before,{str(p):p.read_bytes() for p in destinations(self.root).values()})
        self.assertTrue(audit(self.root)['ready']);self.assertNotIn('PRIVATE KEY',json.dumps(result))
    def test_mismatched_private_key_does_not_write_anything(self):
        data=bundle();data['leaf_key_pem']=bundle()['leaf_key_pem']
        with self.assertRaises(TLSSetupError):import_bundle(data,self.root)
        self.assertFalse((self.root/'assets/certs/leaf_chain_new3.pem').exists())
    def test_expired_leaf_is_rejected(self):
        with self.assertRaises(TLSSetupError) as caught:import_bundle(bundle(expired=True),self.root)
        self.assertEqual(caught.exception.code,'tls_expired_or_not_yet_valid')
    def test_shared_seed_change_is_blocked_while_speakers_run(self):
        data=bundle();import_bundle(data,self.root)
        runtime=self.root.parent/'runtime';(runtime/'device_manager.json').write_text(json.dumps({'active_keys':['one']}))
        self.assertTrue(import_bundle(data,self.root)['ready'])
        with self.assertRaises(TLSSetupError) as caught:import_bundle(bundle(),self.root)
        self.assertEqual(caught.exception.code,'stop_speakers_before_tls_change')
        self.assertEqual((self.root/'assets/certs/leaf_chain_new3.pem').read_text(),data['chain_pem'])
    def test_arbitrary_filename_fields_are_not_accepted(self):
        with self.assertRaises(TLSSetupError):import_bundle({**bundle(),'destination':'../outside'},self.root)
    def test_prepare_repairs_only_missing_service_and_reports_actual_files(self):
        import_bundle(bundle(),self.root)
        paths=destinations(self.root);host=next(h for h in paths if h!='assistant-s3-pa.googleapis.com')
        original={h:p.read_bytes() for h,p in paths.items()};paths[host].unlink()
        self.assertFalse(cached_audit(self.root)['ready'])
        result=prepare_request({},self.root)['tls'];self.assertEqual(result['prepared_hosts'],[host])
        for other,path in paths.items():
            if other!=host:self.assertEqual(path.read_bytes(),original[other])
        report=cached_audit(self.root);self.assertTrue(report['ready']);self.assertEqual(report['last_generated_hosts'],[host])
        self.assertEqual(len(report['services']),len(paths));self.assertTrue(all(s['state']=='ready' for s in report['services']))
        self.assertFalse(report['device_trust_verified']);self.assertNotIn('PRIVATE KEY',json.dumps(report))
    def test_prepare_accepts_no_supplied_host_or_file_path(self):
        for payload in ({'host':'other.example'},{'path':'../outside'},None,[]):
            with self.assertRaises(TLSSetupError):prepare_request(payload,self.root)
    def test_prepare_reports_reload_only_when_new_files_and_running_workers(self):
        import_bundle(bundle(),self.root);runtime=self.root.parent/'runtime'
        (runtime/'device_manager.json').write_text(json.dumps({'active_keys':['one']}))
        self.assertFalse(prepare_request({},self.root)['tls']['reload_required'])
        paths=destinations(self.root);next(p for h,p in paths.items() if h!='assistant-s3-pa.googleapis.com').unlink()
        self.assertTrue(prepare_request({},self.root)['tls']['reload_required'])
    def test_missing_installation_reports_host_list_and_does_not_claim_readiness(self):
        report=audit(self.root);self.assertFalse(report['ready']);self.assertFalse(report['can_prepare'])
        self.assertEqual(report['code'],'tls_bundle_required');self.assertTrue(all(s['state']=='missing' for s in report['services']))
    def test_known_revoked_chain_is_visible_even_when_all_files_are_ready(self):
        data=bundle();parent=x509.load_pem_x509_certificates(data['chain_pem'].encode())[1]
        with patch('setup_tls.REVOKED_INTERMEDIATE',parent.fingerprint(hashes.SHA256()).hex()):
            import_bundle(data,self.root);report=audit(self.root)
        self.assertTrue(report['ready']);self.assertTrue(report['known_revoked_intermediate'])
        self.assertEqual(report['method'],'revoked_intermediate');self.assertFalse(report['device_trust_verified'])
