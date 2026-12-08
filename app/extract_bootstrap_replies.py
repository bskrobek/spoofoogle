"""Extract owned historical bootstrap responses without exposing body values.

Only known auxiliary endpoints are eligible. Source files are read only;
fixtures retain raw HTTP/2 DATA payloads, including any HTTP content encoding.
The manifest contains no request headers, credentials or decoded body values.
No network or device operation exists in this module.
"""
from collections import defaultdict
from dataclasses import dataclass, field
import gzip
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import zlib

from hpack import Decoder
from s3_offline import fields

ROOT = Path(__file__).resolve().parent
# Historical extraction only; runtime uses verified bootstrap_replies fixtures.
SOURCE = ROOT.parent / 'archive' / 'removed-captures'
OUTPUT = ROOT / 'bootstrap_replies'
TARGETS = {
    ('lycraservice-pa.googleapis.com', '/nest.cloud.platform.lycra.LycraService/Get'): 'lycra_get',
    ('lycraservice-pa.googleapis.com', '/nest.cloud.platform.lycra.LycraService/Update'): 'lycra_update',
    ('lycraservice-pa.googleapis.com', '/nest.cloud.platform.lycra.LycraService/ReportResponse'): 'lycra_report_response',
    ('www.googleapis.com', '/experimentsandconfigs/v1/getExperimentsAndConfigs'): 'experiments_and_configs',
    ('play.googleapis.com', '/log'): 'play_log',
}


@dataclass
class Frame:
    kind: int
    flags: int
    stream: int
    payload: bytes


@dataclass
class Response:
    status: str = ''
    content_type: str = ''
    content_encoding: str = ''
    grpc_encoding: str = ''
    grpc_status: str = ''
    body: bytearray = field(default_factory=bytearray)
    ended: bool = False
    reset: bool = False


def frames(path):
    data = Path(path).read_bytes()
    offset = 24 if data.startswith(b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n') else 0
    result = []
    while offset < len(data):
        if offset + 9 > len(data):
            raise ValueError('Truncated HTTP/2 frame header')
        size = int.from_bytes(data[offset:offset + 3], 'big')
        kind, flags = data[offset + 3:offset + 5]
        stream = int.from_bytes(data[offset + 5:offset + 9], 'big') & 0x7fffffff
        end = offset + 9 + size
        if end > len(data):
            raise ValueError('Truncated HTTP/2 frame payload')
        result.append(Frame(kind, flags, stream, data[offset + 9:end]))
        offset = end
    return result


def unpad(payload, flags):
    if not flags & 8:
        return payload
    if not payload or payload[0] >= len(payload):
        raise ValueError('Invalid HTTP/2 padding')
    return payload[1:len(payload) - payload[0]]


def header_limit(receiving_peer_frames):
    # SETTINGS HEADER_TABLE_SIZE from the receiving peer bounds the encoder.
    # Use the maximum advertised bound for this offline direction; the decoder
    # still applies actual HPACK table-size update instructions in wire order.
    maximum = 4096
    for frame in receiving_peer_frames:
        if frame.kind == 4 and not frame.flags & 1:
            if frame.stream or len(frame.payload) % 6:
                raise ValueError('Invalid HTTP/2 SETTINGS frame')
            for offset in range(0, len(frame.payload), 6):
                if int.from_bytes(frame.payload[offset:offset + 2], 'big') == 1:
                    maximum = max(maximum, int.from_bytes(frame.payload[offset + 2:offset + 6], 'big'))
    if maximum > 4_000_000:
        raise ValueError('HPACK table bound exceeds offline memory limit')
    return maximum


def decoded_headers(direction_frames, peer_frames):
    decoder = Decoder(max_header_list_size=262144)
    decoder.max_allowed_table_size = header_limit(peer_frames)
    pending, fragments, initial_flags = None, bytearray(), 0
    for index, frame in enumerate(direction_frames):
        if pending is not None and frame.kind != 9:
            raise ValueError('Interrupted HTTP/2 header block')
        if frame.kind == 1:
            if not frame.stream:
                raise ValueError('HEADERS on stream zero')
            payload = unpad(frame.payload, frame.flags)
            if frame.flags & 32:
                if len(payload) < 5:
                    raise ValueError('Truncated HEADERS priority')
                payload = payload[5:]
            pending, fragments, initial_flags = frame.stream, bytearray(payload), frame.flags
        elif frame.kind == 9:
            if frame.stream != pending:
                raise ValueError('Unexpected HTTP/2 CONTINUATION')
            fragments.extend(frame.payload)
        else:
            continue
        if frame.flags & 4:
            # Other header values exist transiently in the decoder only. Never
            # serialize or print the full header list.
            decoded = decoder.decode(bytes(fragments))
            safe = {name: value for name, value in decoded if name in (
                ':authority', ':path', ':method', ':status', 'content-type',
                'content-encoding', 'grpc-encoding', 'grpc-status')}
            yield index, pending, initial_flags, safe
            pending, fragments = None, bytearray()
    if pending is not None:
        raise ValueError('Unfinished HTTP/2 header block')


def validate_body(raw, response):
    decoded = raw
    encoding = response.content_encoding.lower().strip()
    if encoding == 'gzip':
        decoded = gzip.decompress(raw)  # Includes gzip length/CRC checks.
    elif encoding == 'deflate':
        decoded = zlib.decompress(raw)
    elif encoding not in ('', 'identity'):
        raise ValueError('Unsupported HTTP content encoding')
    content_type = response.content_type.lower().split(';', 1)[0].strip()
    if content_type.startswith('application/grpc'):
        offset, messages = 0, 0
        while offset < len(decoded):
            if offset + 5 > len(decoded):
                raise ValueError('Truncated gRPC message header')
            compressed = decoded[offset]
            size = int.from_bytes(decoded[offset + 1:offset + 5], 'big')
            end = offset + 5 + size
            if compressed not in (0, 1) or size > 4_000_000 or end > len(decoded):
                raise ValueError('Invalid or truncated gRPC message')
            body = decoded[offset + 5:end]
            if compressed:
                if response.grpc_encoding == 'gzip':
                    body = gzip.decompress(body)
                elif response.grpc_encoding == 'deflate':
                    body = zlib.decompress(body)
                else:
                    raise ValueError('Unknown compressed gRPC encoding')
            fields(body)  # Validate protobuf wire layout without decoding values.
            messages += 1
            offset = end
        return {'kind': 'grpc_protobuf', 'messages': messages,
                'http_encoding_verified': encoding or 'identity'}
    if 'protobuf' in content_type or content_type in ('application/x-proto', 'application/proto'):
        fields(decoded)
        kind = 'protobuf'
    elif content_type == 'application/json':
        json.loads(decoded)
        kind = 'json'
    elif content_type == 'application/octet-stream':
        try:
            fields(decoded)
            kind = 'protobuf_wire_valid_octet_stream'
        except ValueError:
            kind = 'opaque_http_body'
    else:
        kind = 'opaque_http_body'
    return {'kind': kind, 'http_encoding_verified': encoding or 'identity'}


def request_profile(raw):
    """Hash protobuf field/wire nesting, excluding all leaf values and lengths.

    Repeated-field occurrence counts/order are retained. Malformed, compressed
    or incomplete request messages raise ValueError; no request bytes are saved.
    """
    def shape(body, depth=0):
        result = []
        for number, wire, value in fields(body):
            item = [number, wire]
            if isinstance(value, bytes):
                nested = []
                if depth < 8:
                    try:
                        nested = shape(value, depth + 1)
                    except ValueError:
                        pass
                item.append(nested if nested else 'bytes')
            result.append(item)
        return result
    offset, profile = 0, []
    while offset < len(raw):
        if offset + 5 > len(raw) or raw[offset] != 0:
            raise ValueError('Unsupported or truncated request gRPC framing')
        size = int.from_bytes(raw[offset + 1:offset + 5], 'big')
        end = offset + 5 + size
        if size > 4_000_000 or end > len(raw):
            raise ValueError('Truncated request gRPC payload')
        profile.append(shape(raw[offset + 5:end]))
        offset = end
    if not profile:
        raise ValueError('Empty request has no routing profile')
    encoded = json.dumps(profile, separators=(',', ':'), ensure_ascii=True).encode('ascii')
    return hashlib.sha256(encoded).hexdigest()


def candidates(request_path, response_path):
    outgoing, incoming = frames(request_path), frames(response_path)
    requests = {}
    for index, stream, flags, headers in decoded_headers(outgoing, incoming):
        if ':authority' in headers and ':path' in headers:
            authority = headers[':authority'].lower()
            host = authority.rsplit(':', 1)[0] if authority.endswith(':443') else authority
            target = (host, urlsplit(headers[':path']).path)
            if target in TARGETS:
                requests[stream] = (target, headers.get(':method', ''))
    response_headers = {index: (stream, flags, headers) for index, stream, flags, headers
                        in decoded_headers(incoming, outgoing)}
    get_requests = defaultdict(bytearray)
    for frame in outgoing:
        if frame.kind == 0 and frame.stream in requests and requests[frame.stream][0][1].endswith('/Get'):
            get_requests[frame.stream].extend(unpad(frame.payload, frame.flags))
    responses = defaultdict(Response)
    for index, frame in enumerate(incoming):
        if index in response_headers:
            stream, flags, headers = response_headers[index]
            reply = responses[stream]
            for name, attr in ((':status', 'status'), ('content-type', 'content_type'),
                    ('content-encoding', 'content_encoding'), ('grpc-encoding', 'grpc_encoding'),
                    ('grpc-status', 'grpc_status')):
                if name in headers:
                    setattr(reply, attr, headers[name])
            if flags & 1:
                reply.ended = True
        elif frame.kind == 0:
            if not frame.stream:
                raise ValueError('DATA on HTTP/2 stream zero')
            reply = responses[frame.stream]
            reply.body.extend(unpad(frame.payload, frame.flags))
            if frame.flags & 1:
                reply.ended = True
        elif frame.kind == 3:
            responses[frame.stream].reset = True
    result = []
    for stream, (target, method) in requests.items():
        reply = responses[stream]
        raw = bytes(reply.body)
        grpc = reply.content_type.lower().startswith('application/grpc')
        complete = reply.ended and (not grpc or reply.grpc_status != '')
        success = complete and reply.status == '200' and (not grpc or reply.grpc_status == '0')
        validation = None
        if success:
            validation = validate_body(raw, reply)
        metadata = {'host': target[0], 'path': target[1], 'method': method,
            'source_file': response_path.name, 'request_source_file': request_path.name,
            'stream': stream, 'length': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
            'http_status': reply.status, 'content_type': reply.content_type,
            'content_encoding': reply.content_encoding, 'grpc_encoding': reply.grpc_encoding,
            'grpc_status': reply.grpc_status or None, 'completeness': 'complete' if complete else 'incomplete',
            'successful': success, 'framing_verified': True, 'validation': validation}
        if target[1].endswith('/Get'):
            request_body = bytes(get_requests[stream])
            metadata['request_profile_sha256'] = request_profile(request_body)
            metadata['request_body_length'] = len(request_body)
        result.append((metadata, raw))
    return result


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    collected, failures, pairs = [], [], 0
    for response_path in sorted(SOURCE.glob('fwd_*_google2mini.bin')):
        match = re.search(r'_(179561\d+)_google2mini\.bin$', response_path.name)
        if not match or not 1795610111 <= int(match.group(1)) <= 1795611864:
            continue
        request_path = response_path.with_name(response_path.name.replace('_google2mini.bin', '_mini2google.bin'))
        try:
            result = candidates(request_path, response_path)
            collected.extend(result)
            pairs += 1
        except Exception as error:
            # Exception text could contain decoded header data in third-party
            # libraries, so retain only its type and a public source filename.
            failures.append({'source_file': response_path.name, 'error_type': type(error).__name__})
    selected, unresolved = [], []
    get_routing = {'scheme': 'grpc-protobuf-structure-v1', 'value_leaves_saved': False,
                   'groups': [], 'ambiguous_profiles': []}
    def save_fixture(chosen, raw, filename, **extra):
        destination = OUTPUT / filename
        destination.write_bytes(raw)
        if hashlib.sha256(destination.read_bytes()).hexdigest() != chosen['sha256']:
            raise ValueError('Written fixture digest differs from captured DATA')
        selected.append(dict(chosen, body_file=filename, **extra))
    for target, slug in TARGETS.items():
        eligible = [(meta, raw) for meta, raw in collected
                    if (meta['host'], meta['path']) == target and meta['successful']]
        if not eligible:
            unresolved.append({'host': target[0], 'path': target[1],
                               'reason': 'No complete successful captured response'})
            continue
        if slug == 'lycra_get':
            grouped = defaultdict(list)
            profiles = defaultdict(set)
            for meta, raw in eligible:
                grouped[meta['length']].append((meta, raw))
                profiles[meta['request_profile_sha256']].add(meta['length'])
            ambiguous = {profile for profile, sizes in profiles.items() if len(sizes) != 1}
            get_routing['ambiguous_profiles'] = sorted(ambiguous)
            get_routing['unique_in_captures'] = not ambiguous
            for size, group in sorted(grouped.items(), reverse=True):
                chosen, raw = max(group, key=lambda pair: (pair[0]['source_file'], pair[0]['stream']))
                match_profiles = sorted({meta['request_profile_sha256'] for meta, body in group} - ambiguous)
                get_routing['groups'].append({'response_length': size,
                    'observations': len(group), 'request_profile_sha256s': match_profiles,
                    'request_body_lengths': sorted({meta['request_body_length'] for meta, body in group})})
                filename = slug + ('' if size == max(grouped) else '_' + str(size)) + '.body.bin'
                save_fixture(chosen, raw, filename, route_id='lycra_get_' + str(size),
                             request_profile_sha256s=match_profiles)
            continue
        else:
            chosen, raw = max(eligible, key=lambda pair: (pair[0]['source_file'], pair[0]['stream'], pair[0]['length']))
        filename = slug + '.body.bin'
        save_fixture(chosen, raw, filename, route_id=slug)
    manifest = {'scope': 'Owned historical auxiliary HTTP/2 response bodies only; no S3 fixtures',
        'source_directory': str(SOURCE), 'parsed_pairs': pairs,
        'selection_policy': 'Latest complete successful response per Lycra Get size/profile group; latest complete successful responses elsewhere',
        'get_routing': get_routing,
        'fixtures': selected, 'unresolved': unresolved,
        'candidates': [meta for meta, raw in collected], 'parse_failures': failures,
        'device_or_network_used': False,
        'limitations': ['Historical opaque bodies may contain device/session identifiers; they are not decoded or printed.',
                       'Protocol framing and captured completion do not prove suitability for a new boot session.']}
    (OUTPUT / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps({'parsed_pairs': pairs, 'candidate_responses': len(collected),
        'selected_fixtures': [{'host': item['host'], 'path': item['path'],
                              'source_file': item['source_file'], 'stream': item['stream'],
                              'length': item['length'], 'completeness': item['completeness']}
                             for item in selected],
        'unresolved': unresolved, 'parse_failures': failures}, indent=2))


if __name__ == '__main__':
    main()
