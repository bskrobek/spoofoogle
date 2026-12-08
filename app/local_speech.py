"""Local SAPI -> Ogg/Opus -> S3 audio field observed in the saved capture."""
from io import BytesIO
from pathlib import Path
import struct
import subprocess
import tempfile
import av
from audit_wire import fields


def vi(value):
    out = bytearray()
    while value > 127:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)


def message(number, value):
    return vi((number << 3) | 2) + vi(len(value)) + value


def integer(number, value):
    return vi(number << 3) + vi(value)


def encode_wav(wav_path):
    target = BytesIO()
    duration = 0
    with av.open(str(wav_path)) as source, av.open(target, 'w', format='ogg') as output:
        stream = output.add_stream('libopus', rate=24000)
        stream.layout = 'mono'
        stream.bit_rate = 32000
        for frame in source.decode(audio=0):
            duration += frame.samples / frame.sample_rate
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode(None):
            output.mux(packet)
    return target.getvalue(), duration


def synthesize(text):
    with tempfile.TemporaryDirectory(prefix='mini-speech-') as work:
        work = Path(work)
        text_file, wav_file = work / 'text.txt', work / 'speech.wav'
        text_file.write_text(text, encoding='utf-8')
        completed = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-File',
                                    str(Path(__file__).with_name('speak.ps1')),
                                    '-TextFile', str(text_file), '-OutputPath', str(wav_file)],
                                   capture_output=True, timeout=30)
        if completed.returncode:
            raise RuntimeError('SAPI failed: ' + completed.stderr.decode(errors='replace')[-2000:])
        return encode_wav(wav_file)


def ogg_pages(audio):
    offset, pages = 0, []
    while offset < len(audio):
        if audio[offset:offset+4] != b'OggS' or offset + 27 > len(audio):
            raise ValueError('Invalid or truncated Ogg page')
        segments = audio[offset + 26]
        header_end = offset + 27 + segments
        if header_end > len(audio):
            raise ValueError('Truncated Ogg lacing table')
        end = header_end + sum(audio[offset+27:header_end])
        if end > len(audio):
            raise ValueError('Truncated Ogg payload')
        pages.append(audio[offset:end])
        offset = end
    return pages


def speech_response(template, tts_submessage):
    """Preserve the operation execution graph, omitting old dialog IDs/times."""
    outer = next(v for n,w,v in fields(template) if n == 116159443 and w == 2)
    inner = next(v for n,w,v in fields(outer) if n == 2 and w == 2)
    operations = bytearray()
    for number, wire, value in fields(inner):
        if number == 3 and wire == 2:
            operations.extend(message(3, tts_submessage if b'tts.OUTPUT' in value else value))
        elif number == 4 and wire == 2:
            execution = b''.join(message(n, v) for n,w,v in fields(value)
                                 if n == 1 and w == 2 and b'ClientExecutionParams' in v)
            if execution:
                operations.extend(message(4, execution))
        elif number == 6 and wire == 0:
            operations.extend(integer(6, value))
    return message(116159443, message(1, b'') + message(2, bytes(operations)) + integer(3, 1))


def audio_messages(audio, duration, first_sequence=0):
    sequence = first_sequence
    for index, page in enumerate(ogg_pages(audio)):
        # Split payloads below the default HTTP/2 maximum DATA frame size.
        # Ogg pages are independently split here; the client concatenates field1.
        for start in range(0, len(page), 12000):
            part = message(1, page[start:start+12000])
            if index == 0 and start == 0:
                part += message(3, integer(1, 24000))
            yield integer(5, sequence) + message(28599812, part)
            sequence += 1
    end_info = integer(1, 24000) + vi((2 << 3) | 5) + struct.pack('<f', duration)
    yield integer(5, sequence) + message(28599812, integer(2, 1) + message(3, end_info))
    yield integer(5, sequence + 1)
    yield integer(1, 1)


def grpc_payload(body):
    return b'\x00' + len(body).to_bytes(4, 'big') + body


class ServerSequence:
    def __init__(self):
        self.streams = {}
        self.next_sequence = 0

    def observe(self, frame):
        if frame[3] != 0:
            return
        stream = int.from_bytes(frame[5:9], 'big') & 0x7fffffff
        data = frame[9:]
        if frame[4] & 8:
            if not data or data[0] >= len(data):
                raise ValueError('Invalid padded DATA')
            data = data[1:len(data)-data[0]]
        pending = self.streams.setdefault(stream, bytearray())
        pending.extend(data)
        while len(pending) >= 5:
            length = int.from_bytes(pending[1:5], 'big')
            if length > 4_000_000:
                raise ValueError('gRPC message exceeds diagnostic limit')
            if len(pending) < 5 + length:
                break
            compressed = pending[0]
            body = bytes(pending[5:5 + length])
            del pending[:5 + length]
            if compressed == 0:
                for number, wire, value in fields(body):
                    if number == 5 and wire == 0:
                        self.next_sequence = max(self.next_sequence, value + 1)
