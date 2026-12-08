"""Bounded TLS bootstrap for the fixed local Mini transport endpoints.

Public CA certificates are pinned. Installation keys are created locally and are
never returned by the panel. This compatibility chain is revoked: a successful
file preparation still requires a voice test on the owner's device firmware.
"""
from datetime import datetime,timezone
from pathlib import Path
import time,urllib.request
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from setup_tls import TLSSetupError,FILES,destinations,public_bytes,verify_child,_derive,_check_path

BUNDLE_DIR=Path(__file__).resolve().parent/'public_tls'
PUBLIC_PINS={
 'issuer':'42c4accd12c4f59597925e1a08a7a90102608543809308d50ec427e118ba1493',
 'parent':'3094025792039a68af6e553686410bdab7c0d4a36b9084cba64202e35d6ebbdd',
 'anchor':'86a1ecba089c4a8d3bbe2734c612ba341d813e043cf9e8a862cd5c57a36bbe6b'}
PUBLIC_URLS={
 'issuer':'https://repository.emsign.com/certs/EMDVTLSCAG3B.crt',
 'anchor':'https://repository.emsign.com/certs/emSignECCRootCAG3.crt'}
MAX_BYTES=65536

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def _download(url,deadline):
    remaining=min(6,deadline-time.monotonic())
    if remaining<=0:raise TimeoutError()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    request=urllib.request.Request(url,headers={'Accept':'application/pkix-cert, application/x-pem-file','Accept-Encoding':'identity'})
    with opener.open(request,timeout=remaining) as response:
        if response.status!=200:raise OSError('Public certificate unavailable')
        parts=[];length=0
        while True:
            if time.monotonic()>=deadline:raise TimeoutError()
            chunk=response.read1(min(8192,MAX_BYTES+1-length))
            if not chunk:return b''.join(parts)
            parts.append(chunk);length+=len(chunk)
            if length>MAX_BYTES:raise TLSSetupError('tls_public_certificate_oversize')

def _certificate(raw,name):
    try:
        if len(raw)>MAX_BYTES:raise ValueError()
        cert=x509.load_pem_x509_certificate(raw) if raw.lstrip().startswith(b'-----BEGIN CERTIFICATE-----') else x509.load_der_x509_certificate(raw)
        if cert.fingerprint(hashes.SHA256()).hex()!=PUBLIC_PINS[name]:raise TLSSetupError('tls_public_pin_mismatch')
        now=datetime.now(timezone.utc)
        if not cert.not_valid_before_utc<=now<cert.not_valid_after_utc:raise TLSSetupError('tls_expired_or_not_yet_valid')
        if not cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:raise ValueError()
        return cert
    except TLSSetupError:raise
    except Exception:raise TLSSetupError('tls_public_certificate_invalid') from None

def _public_chain(progress):
    certificates={};sources={};deadline=time.monotonic()+15
    for name in PUBLIC_PINS:
        if progress:progress('Pobieram i sprawdzam publiczny łańcuch TLS.' if name in PUBLIC_URLS else 'Sprawdzam przypięty publiczny certyfikat łańcucha.')
        raw=None
        if name in PUBLIC_URLS:
            try:raw=_download(PUBLIC_URLS[name],deadline);sources[name]='downloaded'
            except TLSSetupError:raise
            except (OSError,ValueError):pass
        if raw is None:
            try:raw=(BUNDLE_DIR/(name+'.pem')).read_bytes();sources[name]='bundled'
            except OSError:raise TLSSetupError('tls_public_source_unavailable') from None
        certificates[name]=_certificate(raw,name)
    issuer,parent,anchor=(certificates[name] for name in ('issuer','parent','anchor'))
    try:
        if issuer.issuer!=parent.subject or parent.issuer!=anchor.subject or anchor.issuer!=anchor.subject:raise ValueError()
        verify_child(issuer,parent);verify_child(parent,anchor);verify_child(anchor,anchor)
    except Exception:raise TLSSetupError('tls_public_chain_invalid') from None
    return (issuer,parent,anchor),sources

def _issuer_key(issuer):
    expected=issuer.public_key()
    if not isinstance(expected,ec.EllipticCurvePublicKey) or not isinstance(expected.curve,ec.SECP384R1):raise TLSSetupError('tls_issuer_key_unavailable')
    # Only the pinned, publicly compromised intermediate is supported. There is
    # no API for choosing another CA, domain, key-search range or signing input.
    for candidate in range(1,1024):
        key=ec.derive_private_key(candidate,ec.SECP384R1())
        if public_bytes(key.public_key())==public_bytes(expected):return key
    raise TLSSetupError('tls_issuer_key_unavailable')

def initial_bundle(root,progress=None):
    root=Path(root)
    targets=set(destinations(root).values())|{root/'assets/certs'/name for name in FILES.values()}
    for path in targets:
        _check_path(root,path)
        if path.exists():raise TLSSetupError('tls_partial_installation')
    from panel_data import read_json
    from network_environment import legacy_enabled
    if read_json(root.parent/'runtime/device_manager.json',{}).get('active_keys') or (legacy_enabled(root) and read_json(root/'linux_network.json',{}).get('mini_ip')):
        raise TLSSetupError('stop_speakers_before_tls_change')
    chain,sources=_public_chain(progress)
    if progress:progress('Przygotowuję lokalny klucz wystawcy dla profilu zgodności Mini.')
    issuer_key=_issuer_key(chain[0])
    if progress:progress('Tworzę osobny losowy klucz serwera i certyfikaty wymaganych usług.')
    leaf_key=ec.generate_private_key(ec.SECP384R1())
    # _derive expects a leaf followed by its parents; the first entry is unused.
    leaf_chain=_derive([chain[0],chain[0],chain[1]],leaf_key,issuer_key,'assistant-s3-pa.googleapis.com')
    def private(key):return key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode('ascii')
    return {'chain_pem':leaf_chain.decode('ascii'),'leaf_key_pem':private(leaf_key),'issuer_key_pem':private(issuer_key)},sources
