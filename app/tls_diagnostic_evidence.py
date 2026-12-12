"""Read-only TLS evidence. No private-key reads, network probes or TLS policy changes."""
import datetime,math,os,re,ssl,stat
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa,ec,ed25519,ed448

VERSIONS=('MINIMUM_SUPPORTED','MAXIMUM_SUPPORTED','TLSv1','TLSv1_1','TLSv1_2','TLSv1_3')
ALPN=('h2','http/1.1')

def public_google_host(value):
 if not isinstance(value,str) or len(value)>253:return None
 value=value.lower().rstrip('.')
 if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:googleapis\.com|google\.com|gstatic\.com)',value):return None
 return value

def _read(path,root):
 try:
  path=Path(path)
  if path.is_symlink() or not path.resolve().is_relative_to(Path(root).resolve()):return None,'unsafe_path'
  fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_BINARY',0))
  with os.fdopen(fd,'rb') as source:
   info=os.fstat(source.fileno())
   if not stat.S_ISREG(info.st_mode) or info.st_size>65536:return None,'invalid_file'
   data=source.read(65537)
  return (data,'available') if len(data)<=65536 else (None,'invalid_file')
 except FileNotFoundError:return None,'missing'
 except (OSError,ValueError):return None,'unreadable'

def _covers(cert,host):
 try:names=cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
 except x509.ExtensionNotFound:return False
 return any(name==host or name.startswith('*.') and host.endswith(name[1:]) and host.count('.')==name.count('.') for name in names)

def chain_file(root,path,host):
 raw,state=_read(path,root)
 result={'host':host,'state':state,'certificates':[],'currently_valid':None,'expected_host_covered':None,'adjacent_signatures_valid':None}
 if raw is None:return result
 try:
  certs=x509.load_pem_x509_certificates(raw)
  if not certs or len(certs)>8:raise ValueError()
  now=datetime.datetime.now(datetime.timezone.utc)
  for cert in certs:
   key=cert.public_key()
   kind='rsa' if isinstance(key,rsa.RSAPublicKey) else 'ec' if isinstance(key,ec.EllipticCurvePublicKey) else 'ed25519' if isinstance(key,ed25519.Ed25519PublicKey) else 'ed448' if isinstance(key,ed448.Ed448PublicKey) else 'other'
   try:signature=cert.signature_hash_algorithm;signature=signature.name if signature else None
   except Exception:signature=None
   result['certificates'].append({'sha256':cert.fingerprint(hashes.SHA256()).hex(),'not_before_utc':cert.not_valid_before_utc.isoformat(),'not_after_utc':cert.not_valid_after_utc.isoformat(),'public_key_type':kind,'public_key_bits':getattr(key,'key_size',None),'signature_hash':signature if signature in ('sha1','sha224','sha256','sha384','sha512','md5') else None})
  valid=True
  for child,parent in zip(certs,certs[1:]):
   try:child.verify_directly_issued_by(parent)
   except Exception:valid=False
  result.update(state='parsed',currently_valid=all(c.not_valid_before_utc<=now<c.not_valid_after_utc for c in certs),expected_host_covered=_covers(certs[0],host),adjacent_signatures_valid=valid if len(certs)>1 else None)
 except Exception:result.update(state='invalid_certificate',certificates=[])
 return result

def startup_context(root,path,host,context,alpn):
 """File snapshot immediately after load_cert_chain; not a packet capture."""
 chain=chain_file(root,path,host)
 return {'host':host,'chain_sha256':[c['sha256'] for c in chain['certificates']],'minimum_version':context.minimum_version.name,'maximum_version':context.maximum_version.name,'security_level':context.security_level,'alpn':list(alpn),'cipher_suites':[f"0x{v['id']&65535:04x}" for v in context.get_ciphers()[:128]]}

def safe_startup(value,now):
 if not isinstance(value,dict):value={}
 stamp=value.get('captured_at')
 try:
  if type(stamp) not in (int,float) or not math.isfinite(stamp) or not 0<stamp<=now+60:stamp=None
 except OverflowError:stamp=None
 rows=value.get('contexts',[]);rows=rows if isinstance(rows,list) else []
 result=[]
 from speaker_transport_profiles import BOOTSTRAP_HOSTS
 allowed=set(BOOTSTRAP_HOSTS)|{'assistant-s3-pa.googleapis.com','connectivitycheck.gstatic.com'}
 for row in rows[:16]:
  if not isinstance(row,dict) or not isinstance(row.get('host'),str) or row['host'] not in allowed:continue
  fingerprints=row.get('chain_sha256',[]);fingerprints=fingerprints if isinstance(fingerprints,list) else []
  protocols=row.get('alpn',[]);protocols=protocols if isinstance(protocols,list) else []
  level=row.get('security_level')
  result.append({'host':row['host'],'chain_sha256':[v for v in fingerprints[:8] if isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v)],'minimum_version':row.get('minimum_version') if row.get('minimum_version') in VERSIONS else None,'maximum_version':row.get('maximum_version') if row.get('maximum_version') in VERSIONS else None,'security_level':level if type(level) is int and 0<=level<=5 else None,'alpn':[v for v in protocols[:4] if v in ALPN],'cipher_suites':[v for v in row.get('cipher_suites',[])[:128] if isinstance(v,str) and re.fullmatch('0x[a-f0-9]{4}',v)] if isinstance(row.get('cipher_suites'),list) else []})
 return {'available':bool(stamp and result),'captured_at_utc':datetime.datetime.fromtimestamp(stamp,datetime.timezone.utc).isoformat() if stamp else None,'contexts':result,'evidence_type':'file_snapshot_after_context_load_not_packet_capture'}

def report(root,worker,now):
 from setup_tls import destinations
 chains=[chain_file(root,path,host) for host,path in destinations(root).items()]
 startup=safe_startup(worker.get('tls_configuration_at_startup'),now)
 for chain in chains:
  previous=next((v for v in startup['contexts'] if v['host']==chain['host']),None)
  chain['differs_from_startup_snapshot']=([c['sha256'] for c in chain['certificates']]!=previous['chain_sha256']) if startup['available'] and previous and previous['chain_sha256'] and chain['state']=='parsed' else None
 from tls_client_hello import safe_samples,assessment
 samples=safe_samples(worker.get('tls_handshake_samples'),now);observations=[]
 for sample in samples:
  host=sample.get('server_context_host')
  context=next((v for v in startup['contexts'] if v['host']==host),None) if startup['available'] else None
  observations.append(sample|{'assessment':assessment(sample,context),'configuration_context_available':context is not None})
 return {'client_handshakes':{'scope':'worker_lifetime_bounded_samples','max_groups':16,'older_groups_may_be_dropped':True,'observer_available':worker.get('tls_client_hello_observer_enabled') if type(worker.get('tls_client_hello_observer_enabled')) is bool else None,'samples':observations},'files_now':chains,'worker_startup':startup,'device_trust_proven':False,'peer_offered_protocols_measured':any(v['client_hello']['status']=='captured' for v in samples),'limitations':['certificate_metadata_is_not_firmware_trust_proof','no_private_keys_subjects_or_sans_exported','older_workers_have_no_startup_snapshot','no_client_random_session_ids_tickets_psks_or_raw_handshakes_exported','eof_does_not_prove_certificate_rejection']}
