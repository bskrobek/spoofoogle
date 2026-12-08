"""Experimental local ACK for one structurally observed S3 control request.

The six owned historical examples use request119658397 and response119658398.
The response has empty field2, two changing opaque identifiers and flag3.2=1.
No historical identifier/token/body is copied. Local IDs are freshly generated.
The identifier semantics and device acceptance still require a controlled test.
"""
import secrets
from audit_wire import fields


def _integer(number, value):
    return _vi(number << 3) + _vi(value)


def _vi(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def _bytes(number, value):
    return _vi((number << 3) | 2) + _vi(len(value)) + value


def _grpc(value):
    return b'\x00' + len(value).to_bytes(4, 'big') + value


def matches_request(value):
    """Accept only the exact nested shape/flags of the six captured requests."""
    try:
        if len(value) != 61:
            return False
        for number in (2, 6, 1):
            parsed = fields(value)
            if len(parsed) != 1 or parsed[0][:2] != (number, 2):
                return False
            value = parsed[0][2]
        parsed = fields(value)
        if [(n, w) for n, w, v in parsed] != [(1, 2), (2, 2), (3, 0), (4, 0)]:
            return False
        return (len(parsed[0][2]) == 32 and len(parsed[1][2]) == 15
                and parsed[2][2] == 1 and parsed[3][2] == 1)
    except (ValueError, TypeError):
        return False


def _local_id(length):
    return b'local-' + secrets.token_urlsafe(length).encode('ascii')[:length - 6]


def make_ack(value, sequence=0):
    """Return (gRPC_messages, next_sequence) or None for unknown control input."""
    if not matches_request(value):
        return None
    response = (_bytes(1, _local_id(47)) + _bytes(2, b'')
                + _bytes(3, _bytes(1, _local_id(23)) + _integer(2, 1)))
    first = _grpc(_integer(5, sequence) + _bytes(119658398, response))
    done = _grpc(_integer(1, 1) + _integer(5, sequence + 1))
    return (first, done), sequence + 2
