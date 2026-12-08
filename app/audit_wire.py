"""Bounded, read-only protobuf inspection of saved responses."""
from pathlib import Path
import re


def rv(data, offset):
    result = 0
    for shift in range(0, 70, 7):
        if offset >= len(data):
            raise ValueError('short varint')
        byte = data[offset]
        offset += 1
        result |= (byte & 127) << shift
        if byte < 128:
            return result, offset
    raise ValueError('long varint')


def fields(data):
    offset, result = 0, []
    while offset < len(data):
        tag, offset = rv(data, offset)
        number, wire = tag >> 3, tag & 7
        if not number:
            raise ValueError('field zero')
        if wire == 0:
            value, offset = rv(data, offset)
        elif wire in (1, 2, 5):
            if wire == 2:
                length, offset = rv(data, offset)
            else:
                length = 8 if wire == 1 else 4
            if offset + length > len(data):
                raise ValueError('short bytes')
            value = data[offset:offset + length]
            offset += length
        else:
            raise ValueError('unsupported wire type')
        result.append((number, wire, value))
        if len(result) > 1000:
            raise ValueError('too many fields')
    return result


def walk(data, path='', depth=0):
    if depth > 9:
        return
    for number, wire, value in fields(data):
        child = path + '.' + str(number)
        if wire == 0:
            print(child, 'integer', value)
        else:
            safe = re.findall(rb'(?:[a-z_]+\.[A-Z_]+|assistant\.api\.[A-Za-z_.]+)', value)
            print(child, 'bytes', len(value), 'labels=', [v.decode() for v in safe[:8]])
            if value:
                try:
                    fields(value)
                except ValueError:
                    continue
                walk(value, child, depth + 1)


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference',type=Path,help='Saved gRPC reference response')
    parser.add_argument('capture',type=Path,help='Saved HTTP/2 capture to inspect')
    args=parser.parse_args()
    print('REFERENCE RESPONSE STRUCTURE')
    walk(args.reference.read_bytes()[5:])
    data = args.capture.read_bytes()
    offset, streams = 0, {}
    while offset + 9 <= len(data):
        length = int.from_bytes(data[offset:offset+3], 'big')
        kind, flags = data[offset+3:offset+5]
        stream = int.from_bytes(data[offset+5:offset+9], 'big') & 0x7fffffff
        if offset + 9 + length > len(data):
            break
        value = data[offset+9:offset+9+length]
        if kind == 0:
            if flags & 8:
                value = value[1:len(value)-value[0]]
            streams.setdefault(stream, bytearray()).extend(value)
        offset += 9 + length
    print('RECORDED UPSTREAM MESSAGES')
    for stream, raw in streams.items():
        offset, index = 0, 0
        while offset + 5 <= len(raw):
            length = int.from_bytes(raw[offset+1:offset+5], 'big')
            if offset + 5 + length > len(raw):
                break
            body = bytes(raw[offset+5:offset+5+length])
            try:
                summary = [(n, w, len(v) if isinstance(v, bytes) else v) for n,w,v in fields(body)]
            except ValueError:
                summary = 'not a plain protobuf'
            print('stream', stream, 'message', index, 'length', length, 'fields', summary,
                  'ops', [x.decode() for x in re.findall(rb'[a-z_]+\.[A-Z_]+', body)[:6]])
            offset += 5 + length
            index += 1
