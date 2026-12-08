"""Prepare the owner's local Mini test certificate; no CA or network changes.

Uses the already supplied leaf key and matching issuer key. Private material is
never printed or copied. The original S3 certificate is kept separately.
"""
from datetime import datetime, timedelta, timezone
import argparse
import json
from pathlib import Path
import re
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa, padding
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parent
CERTS = ROOT/'assets'/'certs'

def public_bytes(key):
    return key.public_bytes(serialization.Encoding.DER,
                            serialization.PublicFormat.SubjectPublicKeyInfo)

def verify_child(child, parent):
    key = parent.public_key()
    if isinstance(key, ec.EllipticCurvePublicKey):
        key.verify(child.signature, child.tbs_certificate_bytes,
                   ec.ECDSA(child.signature_hash_algorithm))
    elif isinstance(key, rsa.RSAPublicKey):
        key.verify(child.signature, child.tbs_certificate_bytes,
                   padding.PKCS1v15(), child.signature_hash_algorithm)
    else:
        raise ValueError('Unsupported issuer key algorithm')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preserve-dates', action='store_true')
    parser.add_argument('--hostname', default='connectivitycheck.gstatic.com', choices=(
        'connectivitycheck.gstatic.com', 'www.googleapis.com',
        'homeplatformmesh-pa.googleapis.com', 'lycraservice-pa.googleapis.com',
        'gcm-http.googleapis.com', 'play.googleapis.com', 'android.clients.google.com',
        'clients3.google.com', 'tools.google.com', 'www.gstatic.com'))
    parser.add_argument('--output-name', default='local_probe_chain.pem')
    args = parser.parse_args()
    hosts = (args.hostname,)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.pem', args.output_name):
        parser.error('--output-name must be a safe PEM basename')
    if args.output_name.split('.', 1)[0].upper() in {
            'CON', 'PRN', 'AUX', 'NUL', *('COM' + str(i) for i in range(1, 10)),
            *('LPT' + str(i) for i in range(1, 10))}:
        parser.error('--output-name is a reserved Windows filename')
    destination = ROOT / args.output_name
    if destination.resolve().parent != ROOT.resolve():
        parser.error('--output-name must stay within this project directory')
    chain = x509.load_pem_x509_certificates((CERTS / 'leaf_chain_new3.pem').read_bytes())
    leaf_key = serialization.load_pem_private_key(
        (CERTS / 'leaf_googleapis.key.pem').read_bytes(), password=None)
    issuer_key = serialization.load_pem_private_key(
        (CERTS / 'emudhra_intermediate_key.pem').read_bytes(), password=None)
    if public_bytes(leaf_key.public_key()) != public_bytes(chain[0].public_key()):
        raise ValueError('Existing leaf key does not match supplied certificate')
    parents = [cert for cert in chain[1:] if cert.subject == chain[0].issuer
               and public_bytes(cert.public_key()) == public_bytes(issuer_key.public_key())]
    if len(parents) != 1:
        raise ValueError('Provided issuer key does not match current chain issuer')
    parent = parents[0]
    verify_child(chain[0], parent)
    now = datetime.now(timezone.utc)
    expires = min(parent.not_valid_after_utc, now + timedelta(days=365))
    not_before = max(parent.not_valid_before_utc, now - timedelta(days=1))
    if args.preserve_dates and destination.exists():
        previous = x509.load_pem_x509_certificate(destination.read_bytes())
        if public_bytes(previous.public_key()) != public_bytes(leaf_key.public_key()):
            raise ValueError('Date-preservation seed does not match supplied leaf key')
        # Preserve dates when changing only the hostname scope.
        not_before = previous.not_valid_before_utc
        expires = previous.not_valid_after_utc
    if expires <= now:
        raise ValueError('Supplied issuer certificate has expired')
    child = (x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hosts[0])]))
        .issuer_name(parent.subject)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(expires)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host) for host in hosts]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
                       key_encipherment=isinstance(leaf_key, rsa.RSAPrivateKey),
                       data_encipherment=False, key_agreement=False, key_cert_sign=False,
                       crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
        .sign(issuer_key, hashes.SHA256()))
    verify_child(child, parent)
    destination.write_bytes(child.public_bytes(serialization.Encoding.PEM) + b''.join(
        cert.public_bytes(serialization.Encoding.PEM) for cert in chain[1:]))
    report = {'chain_file': destination.name, 'hosts': hosts,
              'not_before': child.not_valid_before_utc.isoformat(),
              'expires': child.not_valid_after_utc.isoformat(),
              'signature_verified_against_supplied_issuer': True,
              'device_trust_verified': False,
              'private_key_copied': False}
    metadata_name = ('local_probe_certificate.json' if args.output_name == 'local_probe_chain.pem'
                     else destination.stem + '_certificate.json')
    (ROOT / metadata_name).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))

if __name__ == '__main__':
    main()
