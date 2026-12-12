import datetime,json,ssl,tempfile,time,unittest
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from tls_diagnostic_evidence import chain_file,public_google_host,startup_context,safe_startup,report

class TLSDiagnosticEvidenceTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
  cls.now=datetime.datetime.now(datetime.timezone.utc)
  cls.name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'private certificate identity')])
  cls.root_cert=x509.CertificateBuilder().subject_name(cls.name).issuer_name(cls.name).public_key(cls.key.public_key()).serial_number(1).not_valid_before(cls.now-datetime.timedelta(days=1)).not_valid_after(cls.now+datetime.timedelta(days=30)).add_extension(x509.BasicConstraints(ca=True,path_length=None),critical=True).sign(cls.key,hashes.SHA256())
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)/'app';self.root.mkdir()
  self.host='assistant-s3-pa.googleapis.com';self.path=self.root/'assets/certs/leaf_chain_new3.pem';self.path.parent.mkdir(parents=True)
  self.write_chain(2)
 def write_chain(self,serial):
  self.leaf=x509.CertificateBuilder().subject_name(self.name).issuer_name(self.name).public_key(self.key.public_key()).serial_number(serial).not_valid_before(self.now-datetime.timedelta(days=1)).not_valid_after(self.now+datetime.timedelta(days=10)).add_extension(x509.SubjectAlternativeName([x509.DNSName(self.host),x509.DNSName('private-device.local')]),critical=False).sign(self.key,hashes.SHA256())
  self.path.write_bytes(self.leaf.public_bytes(serialization.Encoding.PEM)+self.root_cert.public_bytes(serialization.Encoding.PEM))
 def test_public_metadata_does_not_export_subjects_sans_or_pem(self):
  value=chain_file(self.root,self.path,self.host);text=json.dumps(value)
  self.assertEqual(value['state'],'parsed');self.assertTrue(value['currently_valid']);self.assertTrue(value['expected_host_covered']);self.assertTrue(value['adjacent_signatures_valid'])
  self.assertEqual(value['certificates'][0]['sha256'],self.leaf.fingerprint(hashes.SHA256()).hex())
  for private in ('private certificate identity','private-device.local','BEGIN CERTIFICATE',str(self.path)):self.assertNotIn(private,text)
 def test_expected_hostname_mismatch_is_reported_without_exporting_sans(self):
  self.assertFalse(chain_file(self.root,self.path,'clients3.google.com')['expected_host_covered'])
 def test_corrupt_certificate_is_reported_without_contents(self):
  self.path.write_text('private malformed PEM')
  value=chain_file(self.root,self.path,self.host);self.assertEqual(value['state'],'invalid_certificate');self.assertNotIn('private malformed',json.dumps(value))
 def test_oversized_certificate_is_rejected(self):
  self.path.write_bytes(b'x'*65537);self.assertEqual(chain_file(self.root,self.path,self.host)['state'],'invalid_file')
 def test_symlinked_certificate_is_not_followed(self):
  self.path.unlink();outside=self.root.parent/'private.pem';outside.write_text('private external contents');self.path.symlink_to(outside)
  self.assertEqual(chain_file(self.root,self.path,self.host)['state'],'unsafe_path')
 def test_context_snapshot_does_not_change_tls_policy(self):
  context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);before=(context.minimum_version,context.maximum_version,context.security_level)
  value=startup_context(self.root,self.path,self.host,context,('h2',));self.assertEqual((context.minimum_version,context.maximum_version,context.security_level),before);self.assertEqual(value['alpn'],['h2']);self.assertEqual(len(value['chain_sha256']),2)
 def test_file_changes_are_separate_from_startup_evidence(self):
  context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);snapshot={'captured_at':time.time(),'contexts':[startup_context(self.root,self.path,self.host,context,('h2',))]}
  self.write_chain(3)
  value=report(self.root,{'tls_configuration_at_startup':snapshot},time.time())
  row=next(row for row in value['files_now'] if row['host']==self.host);self.assertTrue(row['differs_from_startup_snapshot']);self.assertFalse(value['device_trust_proven']);self.assertFalse(value['peer_offered_protocols_measured'])
 def test_older_worker_has_no_fabricated_startup_snapshot(self):
  value=report(self.root,{},time.time());self.assertFalse(value['worker_startup']['available']);self.assertIsNone(value['files_now'][0]['differs_from_startup_snapshot'])
 def test_untrusted_runtime_fields_are_allowlisted(self):
  value=safe_startup({'captured_at':time.time(),'token':'private token','contexts':[{'host':[], 'secret':'private token'},{'host':self.host,'chain_sha256':['private fingerprint','a'*64],'minimum_version':'private protocol','alpn':['private protocol','h2'],'security_level':'private level','key':'private token'}]},time.time())
  text=json.dumps(value);self.assertNotIn('private',text);self.assertEqual(value['contexts'][0]['chain_sha256'],['a'*64]);self.assertEqual(value['contexts'][0]['alpn'],['h2'])
 def test_nonfinite_or_huge_startup_time_is_unknown(self):
  for stamp in (float('nan'),float('inf'),10**10000,True,'private time'):
   self.assertIsNone(safe_startup({'captured_at':stamp},time.time())['captured_at_utc'])
 def test_google_domain_validation_rejects_lan_addresses_and_urls(self):
  for value in ('10.42.0.17','speaker.local','http://clients3.google.com/token','clients3.google.com?key=private','clients3.google.com.evil.test','googleapis.com.evil.test','private host.googleapis.com',None):self.assertIsNone(public_google_host(value))
  self.assertEqual(public_google_host('www.google.com'),'www.google.com');self.assertEqual(public_google_host('gcm-http.googleapis.com'),'gcm-http.googleapis.com')

 def test_selected_context_is_not_guessed_from_sni(self):
  from tls_client_hello import HandshakeObserver,remember
  from test_tls_client_hello import hello
  now=time.time();observer=HandshakeObserver('clients3.google.com');observer.message('read',22,1,hello(alpn=(b'http/1.1',)))
  worker={'tls_handshake_samples':remember([],observer.finish('accepted'),now),'tls_configuration_at_startup':{'captured_at':now,'contexts':[{'host':self.host,'alpn':['h2']},{'host':'clients3.google.com','alpn':['http/1.1']}]}}
  sample=report(self.root,worker,now)['client_handshakes']['samples'][0];self.assertTrue(sample['configuration_context_available']);self.assertEqual(sample['assessment']['alpn_overlap'],'present')
 def test_missing_selected_context_does_not_assume_default(self):
  from tls_client_hello import HandshakeObserver,remember
  from test_tls_client_hello import hello
  now=time.time();observer=HandshakeObserver();observer.message('read',22,1,hello(alpn=(b'http/1.1',)))
  worker={'tls_handshake_samples':remember([],observer.finish('tls_error','UNEXPECTED_EOF_WHILE_READING'),now),'tls_configuration_at_startup':{'captured_at':now,'contexts':[{'host':self.host,'alpn':['h2']}]}}
  sample=report(self.root,worker,now)['client_handshakes']['samples'][0];self.assertFalse(sample['configuration_context_available']);self.assertEqual(sample['assessment']['alpn_overlap'],'unknown')
