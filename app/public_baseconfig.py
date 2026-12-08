"""Validate/cache a public Cast bootstrap response; never fetches any network URL."""
import argparse
import hashlib
import json
from pathlib import Path
import secrets

URL = 'https://clients3.google.com/cast/chromecast/device/baseconfig'
HOST = 'clients3.google.com'
PATH = '/cast/chromecast/device/baseconfig'
MAX_BYTES = 4_000_000


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate configuration field')
        result[key] = value
    return result


def validate(body):
    if not isinstance(body, bytes) or not 4 < len(body) <= MAX_BYTES:
        raise ValueError('Invalid public configuration size')
    if not body.startswith(b")]}'"):
        raise ValueError('Missing expected XSSI prefix')
    def reject_constant(value):
        raise ValueError('Nonstandard JSON constant')
    try:
        value = json.loads(body[4:].decode('utf-8'), object_pairs_hook=_pairs,
                           parse_constant=reject_constant)
    except (UnicodeError, RecursionError) as error:
        raise ValueError('Invalid public configuration encoding') from error
    if not isinstance(value, dict) or not isinstance(value.get('applications'), list):
        raise ValueError('Missing applications list')
    if not isinstance(value.get('enabled_app_ids'), list):
        raise ValueError('Missing enabled app IDs')
    if any(not isinstance(item, dict) or not isinstance(item.get('app_id'), str)
           for item in value['applications']):
        raise ValueError('Invalid application entries')
    if any(not isinstance(item, str) for item in value['enabled_app_ids']):
        raise ValueError('Invalid enabled app IDs')
    if not value['applications'] and not value['enabled_app_ids']:
        raise ValueError('Refusing an empty application configuration')
    voice_key = value.get('s3_api_key', value.get('s3ApiKey'))
    control = value.get('remote_control_app_config', value.get('remoteControlAppConfig'))
    return {'source': URL, 'sha256': hashlib.sha256(body).hexdigest(),
            'size_bytes': len(body), 'application_count': len(value['applications']),
            'enabled_app_count': len(value['enabled_app_ids']),
            's3_key_field_present': isinstance(voice_key, str) and bool(voice_key.strip()),
            'remote_control_config_present': isinstance(control, dict) and bool(control),
            'device_acceptance_verified': False}


def require_voice_fields(report):
    if not report['s3_key_field_present'] or not report['remote_control_config_present']:
        raise ValueError('Configuration lacks observed voice/bootstrap fields; refusing replay')


def metadata_path(path):
    return Path(path).with_name('public_baseconfig.metadata.json')


def read_bounded(path):
    with Path(path).open('rb') as source:
        body = source.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError('Public configuration exceeds size limit')
    return body


def load(path):
    body = read_bounded(path)
    actual = validate(body)
    require_voice_fields(actual)
    recorded = json.loads(metadata_path(path).read_text(encoding='utf-8'))
    if any(recorded.get(key) != actual[key] for key in ('sha256', 'size_bytes', 'source')):
        raise ValueError('Public configuration hash or provenance mismatch')
    return body


def _install_body(body, destination, provenance=None):
    destination = Path(destination)
    report = validate(body)
    require_voice_fields(report)
    if provenance:
        report.update(provenance)
    temporary = destination.with_suffix(destination.suffix + '.tmp')
    temporary.write_bytes(body)
    temporary.replace(destination)
    report_path = metadata_path(destination)
    temporary_report = report_path.with_suffix('.json.tmp')
    temporary_report.write_text(json.dumps(report, indent=2), encoding='utf-8')
    temporary_report.replace(report_path)
    return report


def install(candidate, destination):
    return _install_body(read_bounded(candidate), destination)


def prepare_local_s3(candidate, destination):
    """Keep full public config; add only a local-only S3 identifier when absent.

    The isolated S3 server does not authenticate this field or connect to Google.
    Never substitute a real account token, API credential or historical value.
    """
    original = read_bounded(candidate)
    original_report = validate(original)
    if not original_report['remote_control_config_present']:
        raise ValueError('Refusing incomplete public bootstrap configuration')
    document = json.loads(original[4:])
    changed = []
    if not original_report['s3_key_field_present']:
        document['s3_api_key'] = 'local-mini-s3-' + secrets.token_hex(16)
        changed.append('s3_api_key')
    derived = b")]}'\n" + json.dumps(document, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode('utf-8')
    return _install_body(derived, destination, {
        'source_sha256': hashlib.sha256(original).hexdigest(),
        'local_overrides': changed, 'google_upstream_required': False})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--install-to', type=Path)
    parser.add_argument('--prepare-local-s3', action='store_true')
    args = parser.parse_args()
    if args.prepare_local_s3 and not args.install_to:
        parser.error('--prepare-local-s3 requires --install-to')
    report = (prepare_local_s3(args.candidate, args.install_to) if args.prepare_local_s3
              else install(args.candidate, args.install_to) if args.install_to
              else validate(read_bounded(args.candidate)))
    print(json.dumps(report))
