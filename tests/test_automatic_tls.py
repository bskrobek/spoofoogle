from datetime import datetime,timedelta,timezone
from pathlib import Path
import json,tempfile,unittest
from unittest.mock import patch
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from setup_tls import ensure,audit,cached_audit,destinations,TLSSetupError

def public_test_chain():
    now=datetime.now(timezone.utc)
    issuer=ec.derive_private_key(29,ec.SECP384R1());parent=ec.generate_private_key(ec.SECP384R1());anchor=ec.generate_private_key(ec.SECP384R1())
    def name(value):return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,value)])
    def certificate(subject,public,issuer_name,signer,serial):
        return (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name(issuer_name)).public_key(public)
                .serial_number(serial).not_valid_before(now-timedelta(days=2)).not_valid_after(now+timedelta(days=400))
                .add_extension(x509.BasicConstraints(ca=True,path_length=None),critical=True).sign(signer,hashes.SHA256()))
    return {'issuer':certificate('Test issuer',issuer.public_key(),'Test parent',parent,1),
            'parent':certificate('Test parent',parent.public_key(),'Test anchor',anchor,2),
            'anchor':certificate('Test anchor',anchor.public_key(),'Test anchor',anchor,3)}

class AutomaticTLSTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'app';self.root.mkdir();self.public=Path(self.temp.name)/'public';self.public.mkdir()
        self.chain=public_test_chain();self.pins={name:cert.fingerprint(hashes.SHA256()).hex() for name,cert in self.chain.items()}
        for name,cert in self.chain.items():(self.public/(name+'.pem')).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        for target,value in [('automatic_tls.BUNDLE_DIR',self.public),('automatic_tls.PUBLIC_PINS',self.pins),('setup_tls.REVOKED_INTERMEDIATE',self.pins['issuer'])]:
            item=patch(target,value);item.start();self.addCleanup(item.stop)
        item=patch('automatic_tls._download',side_effect=OSError('synthetic offline'));self.download=item.start();self.addCleanup(item.stop)
    def test_empty_installation_creates_every_fixed_service_without_an_import(self):
        self.assertTrue(audit(self.root)['can_initialize']);stages=[]
        result=ensure(self.root,automatic=True,progress=stages.append)
        self.assertTrue(result['automatic_initialized']);self.assertEqual(set(result['prepared_hosts']),set(destinations(self.root)))
        self.assertTrue(all(path.is_file() for path in destinations(self.root).values()));self.assertTrue(stages)
        state=cached_audit(self.root);self.assertTrue(state['ready']);self.assertTrue(state['automatic_initialized'])
        self.assertTrue(state['known_revoked_intermediate']);self.assertFalse(state['device_trust_verified'])
        self.assertNotIn('PRIVATE KEY',json.dumps(result));self.assertNotIn('PRIVATE KEY',json.dumps(state))
        for path in (self.root/'assets/certs').glob('*key.pem'):self.assertEqual(path.stat().st_mode&0o777,0o600)
    def test_second_check_preserves_keys_certificates_and_does_not_download(self):
        ensure(self.root,automatic=True);before={p:p.read_bytes() for p in (self.root/'assets/certs').iterdir()};self.download.reset_mock()
        self.assertEqual(ensure(self.root,automatic=True)['prepared_hosts'],[])
        self.download.assert_not_called();self.assertEqual(before,{p:p.read_bytes() for p in before})
        self.assertTrue(cached_audit(self.root)['automatic_initialized'])
    def test_each_installation_gets_an_independent_random_server_key(self):
        other=Path(self.temp.name)/'another/app';other.mkdir(parents=True)
        ensure(self.root,automatic=True);ensure(other,automatic=True)
        self.assertNotEqual((self.root/'assets/certs/leaf_googleapis.key.pem').read_bytes(),(other/'assets/certs/leaf_googleapis.key.pem').read_bytes())
    def test_downloaded_identity_mismatch_fails_without_writing_private_material(self):
        self.download.side_effect=None;self.download.return_value=self.chain['anchor'].public_bytes(serialization.Encoding.DER)
        with self.assertRaises(TLSSetupError) as caught:ensure(self.root,automatic=True)
        self.assertEqual(caught.exception.code,'tls_public_pin_mismatch');self.assertFalse((self.root/'assets/certs').exists())
    def test_partial_installation_is_not_overwritten(self):
        path=self.root/'assets/certs/leaf_googleapis.key.pem';path.parent.mkdir(parents=True);path.write_bytes(b'EXISTING')
        with self.assertRaises(TLSSetupError) as caught:ensure(self.root,automatic=True)
        self.assertEqual(caught.exception.code,'tls_partial_installation');self.assertEqual(path.read_bytes(),b'EXISTING')
        self.download.assert_not_called()
    def test_active_workers_prevent_first_installation(self):
        runtime=self.root.parent/'runtime';runtime.mkdir();(runtime/'device_manager.json').write_text(json.dumps({'active_keys':['one']}))
        with self.assertRaises(TLSSetupError) as caught:ensure(self.root,automatic=True)
        self.assertEqual(caught.exception.code,'stop_speakers_before_tls_change');self.download.assert_not_called()
    def test_corrupted_public_fallback_fails_without_creating_keys(self):
        (self.public/'issuer.pem').write_bytes(b'NOT A CERTIFICATE')
        with self.assertRaises(TLSSetupError):ensure(self.root,automatic=True)
        self.assertFalse((self.root/'assets/certs').exists())
    def test_valid_downloads_are_used_and_verified(self):
        by_url={'https://repository.emsign.com/certs/EMDVTLSCAG3B.crt':self.chain['issuer'].public_bytes(serialization.Encoding.DER),
                'https://repository.emsign.com/certs/emSignECCRootCAG3.crt':self.chain['anchor'].public_bytes(serialization.Encoding.DER)}
        self.download.side_effect=lambda url,deadline:by_url[url]
        result=ensure(self.root,automatic=True)
        self.assertEqual(result['public_sources'],{'issuer':'downloaded','parent':'bundled','anchor':'downloaded'})
