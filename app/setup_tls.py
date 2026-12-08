"""Validate or initialize installation TLS and derive fixed service certificates.

Automatic bootstrap uses pinned public CA data; private keys stay local. File
readiness never implies that device firmware accepts this compatibility chain.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import hashlib,os,tempfile,threading,time
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID,ExtendedKeyUsageOID
from prepare_local_tls import public_bytes,verify_child
from speaker_transport_profiles import BOOTSTRAP_HOSTS
from setup_store import locked

FILES={'chain_pem':'leaf_chain_new3.pem','leaf_key_pem':'leaf_googleapis.key.pem','issuer_key_pem':'emudhra_intermediate_key.pem'}
_audit_cache={};_audit_lock=threading.Lock()
REVOKED_INTERMEDIATE='42c4accd12c4f59597925e1a08a7a90102608543809308d50ec427e118ba1493'

def _trust(chain):
    revoked=any(cert.fingerprint(hashes.SHA256()).hex()==REVOKED_INTERMEDIATE for cert in chain)
    return {'method':'revoked_intermediate' if revoked else 'supplied_chain',
            'known_revoked_intermediate':revoked,'device_trust_verified':False,
            'message':('Zestaw TLS zawiera unieważniony certyfikat pośredni „EM DV TLS CA - G3B”. Działające głośniki nadal go akceptują — nie musisz nic zmieniać. Inny firmware może go odrzucić.' if revoked else 'Akceptacja certyfikatów wymaga testu na konkretnym urządzeniu.')}

def report_path(root):return Path(root).parent/'runtime/tls_setup/status.json'

class TLSSetupError(ValueError):
    def __init__(self,code):self.code=code;super().__init__(code)

def destinations(root):
    root=Path(root)
    return {'assistant-s3-pa.googleapis.com':root/'assets/certs/leaf_chain_new3.pem',
            'connectivitycheck.gstatic.com':root/'local_probe_chain.pem',
            **{host:root/('bootstrap_'+host.replace('.','_')+'_chain.pem') for host in BOOTSTRAP_HOSTS}}

def _check_path(root,path):
    if path.is_symlink() or not path.resolve().is_relative_to(Path(root).resolve()):raise TLSSetupError('unsafe_tls_path')

def _material(chain_raw,leaf_raw,issuer_raw=None):
    try:
        chain=x509.load_pem_x509_certificates(chain_raw)
        leaf=serialization.load_pem_private_key(leaf_raw,password=None)
        if len(chain)<2 or public_bytes(leaf.public_key())!=public_bytes(chain[0].public_key()):raise ValueError()
        for child,parent in zip(chain,chain[1:]):verify_child(child,parent)
        now=datetime.now(timezone.utc)
        if any(not c.not_valid_before_utc<=now<c.not_valid_after_utc for c in chain):raise TLSSetupError('tls_expired_or_not_yet_valid')
        issuer=None
        if issuer_raw is not None:
            issuer=serialization.load_pem_private_key(issuer_raw,password=None)
            if public_bytes(issuer.public_key())!=public_bytes(chain[1].public_key()):raise ValueError()
        return chain,leaf,issuer
    except TLSSetupError:raise
    except Exception:raise TLSSetupError('invalid_tls_material') from None

def _valid_host(path,host,leaf,parents=None):
    try:
        chain=x509.load_pem_x509_certificates(path.read_bytes());now=datetime.now(timezone.utc)
        if len(chain)<2 or public_bytes(chain[0].public_key())!=public_bytes(leaf.public_key()):return False
        if parents is not None and [c.fingerprint(hashes.SHA256()) for c in chain[1:]]!=[c.fingerprint(hashes.SHA256()) for c in parents]:return False
        if any(not c.not_valid_before_utc<=now<c.not_valid_after_utc for c in chain):return False
        for child,parent in zip(chain,chain[1:]):verify_child(child,parent)
        names=chain[0].extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
        return any(n.lower()==host or (n.startswith('*.') and host.endswith(n[1:].lower()) and host.count('.')==n.count('.')) for n in names)
    except Exception:return False

def _write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    descriptor,pending=tempfile.mkstemp(prefix='.tls_setup_',dir=path.parent)
    try:
        with os.fdopen(descriptor,'wb') as output:output.write(data);output.flush();os.fsync(output.fileno())
        os.replace(pending,path)
    finally:
        if os.path.exists(pending):os.unlink(pending)

def _derive(chain,leaf,issuer,host):
    now=datetime.now(timezone.utc);parent=chain[1]
    child=(x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,host)]))
        .issuer_name(parent.subject).public_key(leaf.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(max(parent.not_valid_before_utc,now-timedelta(days=1)))
        .not_valid_after(min(parent.not_valid_after_utc,now+timedelta(days=365)))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]),critical=False)
        .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
        .add_extension(x509.KeyUsage(digital_signature=True,content_commitment=False,key_encipherment=isinstance(leaf.public_key(),rsa.RSAPublicKey),data_encipherment=False,key_agreement=False,key_cert_sign=False,crl_sign=False,encipher_only=False,decipher_only=False),critical=True)
        .sign(issuer,hashes.SHA256()))
    verify_child(child,parent)
    return child.public_bytes(serialization.Encoding.PEM)+b''.join(c.public_bytes(serialization.Encoding.PEM) for c in chain[1:])

def _ensure(root):
    root=Path(root);certs=root/'assets/certs'
    for name in FILES.values():_check_path(root,certs/name)
    if not (certs/FILES['chain_pem']).is_file() or not (certs/FILES['leaf_key_pem']).is_file():raise TLSSetupError('tls_bundle_required')
    chain_raw=(certs/FILES['chain_pem']).read_bytes();leaf_raw=(certs/FILES['leaf_key_pem']).read_bytes()
    issuer_path=certs/FILES['issuer_key_pem']
    chain,leaf,issuer=_material(chain_raw,leaf_raw,issuer_path.read_bytes() if issuer_path.is_file() else None)
    prepared=[];pending={}
    for host,path in destinations(root).items():
        _check_path(root,path)
        if _valid_host(path,host,leaf,chain[1:]):continue
        if host=='assistant-s3-pa.googleapis.com':raise TLSSetupError('s3_certificate_name_mismatch')
        if issuer is None:raise TLSSetupError('issuer_key_required')
        pending[path]=_derive(chain,leaf,issuer,host);prepared.append(host)
    # Validate everything before changing shared files.
    for path,body in pending.items():_write(path,body)
    from panel_data import atomic_json,read_json
    result={'ready':True,'prepared_hosts':prepared,'host_count':len(destinations(root)),**_trust(chain),
            'seed_fingerprint':chain[0].fingerprint(hashes.SHA256()).hex(),'expires':chain[0].not_valid_after_utc.isoformat(),
            'checked_at':time.time(),'reload_required':bool(prepared and read_json(root.parent/'runtime/device_manager.json',{}).get('active_keys'))}
    prior=read_json(report_path(root),{})
    provenance={key:prior[key] for key in ('automatic_initialized','public_sources') if key in prior} if prior.get('seed_fingerprint')==result['seed_fingerprint'] else {}
    atomic_json(report_path(root),{**provenance,'seed_fingerprint':result['seed_fingerprint'],'checked_at':result['checked_at'],'prepared_hosts':prepared,'reload_required':result['reload_required']})
    return result

def ensure(root,automatic=False,progress=None):
    root=Path(root)
    with locked(root):
        if automatic and not all((root/'assets/certs'/FILES[name]).is_file() for name in ('chain_pem','leaf_key_pem')):
            from automatic_tls import initial_bundle
            data,sources=initial_bundle(root,progress)
            result=_import_bundle(data,root)
            hosts=['assistant-s3-pa.googleapis.com',*result['prepared_hosts']]
            from panel_data import atomic_json,read_json
            report=read_json(report_path(root),{})
            report.update(automatic_initialized=True,public_sources=sources,prepared_hosts=hosts)
            atomic_json(report_path(root),report)
            return {**result,'prepared_hosts':hosts,'automatic_initialized':True,'public_sources':sources}
        return _ensure(root)

def audit(root):
    root=Path(root);certs=root/'assets/certs'
    services=[{'host':host,'state':'missing' if not path.is_file() else 'unchecked'} for host,path in destinations(root).items()]
    try:
        for name in FILES.values():_check_path(root,certs/name)
        chain,leaf,_=_material((certs/FILES['chain_pem']).read_bytes(),(certs/FILES['leaf_key_pem']).read_bytes())
        for path in destinations(root).values():_check_path(root,path)
        missing=[];expirations=[]
        for item,(host,path) in zip(services,destinations(root).items()):
            valid=_valid_host(path,host,leaf,chain[1:]);item['state']='ready' if valid else 'invalid' if path.is_file() else 'missing'
            if not valid:missing.append(host)
            else:
                expires=min(c.not_valid_after_utc for c in x509.load_pem_x509_certificates(path.read_bytes()))
                item['expires']=expires.isoformat();expirations.append(expires)
        from panel_data import read_json
        report=read_json(report_path(root),{})
        return {'ready':not missing,'missing_hosts':missing,'can_prepare':not missing or (certs/FILES['issuer_key_pem']).is_file(),
                'services':services,'expires':chain[0].not_valid_after_utc.isoformat(),
                'next_expiry':min(expirations).isoformat() if expirations else None,
                'last_checked':report.get('checked_at'),'last_generated_hosts':report.get('prepared_hosts',[]),
                'automatic_initialized':report.get('automatic_initialized',False),'public_sources':report.get('public_sources',{}),**_trust(chain)}
    except FileNotFoundError:
        targets=set(destinations(root).values())|{root/'assets/certs'/name for name in FILES.values()}
        fresh=not any(path.exists() for path in targets)
        return {'ready':False,'code':'tls_bundle_required','can_prepare':False,'can_initialize':fresh,'services':services}
    except TLSSetupError as error:return {'ready':False,'code':error.code,'can_prepare':False,'services':services}

def cached_audit(root):
    root=Path(root);paths=set(destinations(root).values())|{root/'assets/certs'/name for name in FILES.values()}|{report_path(root)}
    stamp=tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) if p.exists() else (str(p),None) for p in sorted(paths))
    with _audit_lock:
        key=str(root.resolve());entry=_audit_cache.get(key)
        if entry is None or entry[0]!=stamp:_audit_cache[key]=(stamp,audit(root))
        return dict(_audit_cache[key][1])

def prepare_request(data,root):
    if data!={} or not isinstance(data,dict):raise TLSSetupError('invalid_prepare_request')
    return {'tls':ensure(root,automatic=True)}

def _import_bundle(data,root):
    if not isinstance(data,dict) or set(data)!=set(FILES):raise TLSSetupError('invalid_tls_bundle')
    if any(not isinstance(value,str) or not 1<=len(value)<=24000 for value in data.values()):raise TLSSetupError('invalid_tls_bundle')
    raw={key:value.encode('ascii') for key,value in data.items()}
    chain,leaf,issuer=_material(raw['chain_pem'],raw['leaf_key_pem'],raw['issuer_key_pem'])
    root=Path(root)
    certs=root/'assets/certs';paths={key:certs/name for key,name in FILES.items()}
    for path in paths.values():_check_path(root,path)
    changed=any(not path.is_file() or path.read_bytes()!=raw[key] for key,path in paths.items())
    if not changed:return _ensure(root)
    from panel_data import read_json
    if read_json(root.parent/'runtime/device_manager.json',{}).get('active_keys'):raise TLSSetupError('stop_speakers_before_tls_change')
    from network_environment import legacy_enabled
    if legacy_enabled(root) and read_json(root/'linux_network.json',{}).get('mini_ip'):raise TLSSetupError('stop_speakers_before_tls_change')
    targets=set(paths.values())|set(destinations(root).values())
    snapshots={p:p.read_bytes() if p.is_file() else None for p in targets}
    try:
        for key,path in paths.items():_write(path,raw[key])
        return _ensure(root)
    except Exception:
        for path,body in snapshots.items():
            if body is None:path.unlink(missing_ok=True)
            else:_write(path,body)
        raise

def import_bundle(data,root):
    with locked(root):return _import_bundle(data,Path(root))
