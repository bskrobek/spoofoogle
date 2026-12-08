"""Historical S3 playback experiment, never a default response.

Only writes through the supplied s3_offline.OutputAdapter. Does not open sockets,
launch Cast, call Google, or play audio by itself. Original session-bound opaque
fields remain unchanged; successful delivery/playback is not established.
"""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).parent
FIXTURE = ROOT / 'assets'/'speech_template.grpc'
MANIFEST = ROOT / 'assets'/'speech_template_manifest.json'

def load_reference():
    raw = FIXTURE.read_bytes()
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    if hashlib.sha256(raw).hexdigest() != manifest['fixture_sha256']:
        raise ValueError('reference fixture digest mismatch')
    messages, pos = [], 0
    while pos < len(raw):
        if len(raw) - pos < 5 or raw[pos] != 0:
            raise ValueError('invalid gRPC reference framing')
        size = int.from_bytes(raw[pos+1:pos+5], 'big')
        end = pos + 5 + size
        if end > len(raw):
            raise ValueError('truncated gRPC reference')
        messages.append(raw[pos:end])
        pos = end
    if len(messages) != 18:
        raise ValueError('expected messages 49..66')
    return messages

def canonical_frame(kind, stream, payload=b'', flags=0):
    if not 0 < stream < 2**31 or len(payload) > 16384:
        raise ValueError('invalid stream or oversized HTTP/2 DATA fragment')
    return len(payload).to_bytes(3, 'big') + bytes((kind, flags)) + stream.to_bytes(4, 'big') + payload

def send_reference(output, stream, *, finish=True):
    """Send original response 49..66 via OutputAdapter; caller opts into playback.

    Finish marker is an internal canonical HEADERS sentinel, not encoded HPACK.
    s3_offline.OutputAdapter translates it into fresh valid grpc-status trailers.
    Never send this sentinel directly over a real TLS/HTTP2 socket.
    """
    messages = load_reference()  # validate entire fixture before first write
    for message in messages:
        for offset in range(0, len(message), 16384):
            output.sendall(canonical_frame(0, stream, message[offset:offset+16384]))
    if finish:
        output.sendall(canonical_frame(1, stream, flags=5))

def reference_callback(request, output, stream, sequence):
    """Explicit replacement on_question callback for one controlled replay test."""
    send_reference(output, stream)

if __name__ == '__main__':
    # Pure validation. Running this file does not send or play anything.
    messages = load_reference()
    print(json.dumps({'messages': len(messages), 'grpc_bytes': sum(map(len, messages)),
                      'mode': 'offline validation only'}))
