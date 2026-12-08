"""Prepare five public bootstrap chains using the supplied existing issuer.

Local crypto only. No private keys are copied, printed or generated, no roots
are installed, and the original S3 chain and accepted gstatic seed stay intact.
"""
import json
from pathlib import Path
import subprocess
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
from prepare_local_tls import public_bytes, verify_child

ROOT = Path(__file__).resolve().parent


def main():
    seed_path = ROOT / 'local_probe_chain.pem'
    seed_bytes = seed_path.read_bytes()
    seed = x509.load_pem_x509_certificates(seed_bytes)
    if len(seed) != 3 or not isinstance(seed[0].public_key(), ec.EllipticCurvePublicKey):
        raise ValueError('Expected existing three-certificate EC health-probe chain')
    reports = []
    for host in ('www.googleapis.com', 'homeplatformmesh-pa.googleapis.com',
                 'lycraservice-pa.googleapis.com', 'gcm-http.googleapis.com',
                 'play.googleapis.com'):
        name = 'bootstrap_' + host.replace('.', '_') + '_chain.pem'
        destination = ROOT / name
        if destination.resolve().parent != ROOT:
            raise ValueError('Bootstrap chain must stay in the project directory')
        destination.write_bytes(seed_bytes)  # PUBLIC certificate seed only.
        subprocess.run([sys.executable, '-B', '-X', 'utf8',
            str(ROOT / 'prepare_local_tls.py'), '--hostname', host,
            '--output-name', name, '--preserve-dates'], check=True,
            stdout=subprocess.DEVNULL)
        chain = x509.load_pem_x509_certificates(destination.read_bytes())
        if len(chain) != len(seed):
            raise ValueError('Prepared chain length changed')
        child = chain[0]
        if child.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value != host:
            raise ValueError('Incorrect bootstrap leaf CN')
        if child.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName) != [host]:
            raise ValueError('Expected exact singleton bootstrap SAN')
        usage = child.extensions.get_extension_for_class(x509.KeyUsage).value
        if not usage.digital_signature or usage.key_encipherment:
            raise ValueError('Expected EC digital-signature-only usage')
        eku = child.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        if list(eku) != [ExtendedKeyUsageOID.SERVER_AUTH]:
            raise ValueError('Expected serverAuth EKU only')
        if public_bytes(child.public_key()) != public_bytes(seed[0].public_key()):
            raise ValueError('Supplied leaf public key changed')
        if child.issuer != seed[0].issuer:
            raise ValueError('Supplied leaf issuer changed')
        if (child.not_valid_before_utc, child.not_valid_after_utc) != (
                seed[0].not_valid_before_utc, seed[0].not_valid_after_utc):
            raise ValueError('Accepted health certificate dates were not preserved')
        if [c.fingerprint(hashes.SHA256()) for c in chain[1:]] != [
                c.fingerprint(hashes.SHA256()) for c in seed[1:]]:
            raise ValueError('Intermediate or bridge changed')
        for child_cert, parent in zip(chain, chain[1:]):
            verify_child(child_cert, parent)
        reports.append({'host': host, 'chain_file': name,
            'leaf_sha256': child.fingerprint(hashes.SHA256()).hex(),
            'exact_cn_and_san': True, 'digital_signature_only': True,
            'same_leaf_public_key': True, 'same_issuer_and_dates': True,
            'chain_signatures_verified': True, 'device_trust_verified': False})
    if seed_path.read_bytes() != seed_bytes:
        raise ValueError('Accepted health probe seed unexpectedly changed')
    report = {'prepared': reports, 'private_key_copied': False,
              'original_s3_modified': False, 'health_probe_modified': False,
              'network_used': False, 'device_trust_verified': False}
    (ROOT / 'bootstrap_certificates.json').write_text(
        json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
