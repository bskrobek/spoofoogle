"""Decode Mini audio without duplicating headers or merging independent FLAC streams."""
from io import BytesIO
from pathlib import Path
import av
import numpy as np
import soundfile as sf


def flac_headers(data):
    positions, offset = [], 0
    while True:
        offset = data.find(b'fLaC', offset)
        if offset < 0:
            return positions
        if len(data) >= offset + 42 and data[offset+4] & 127 == 0 and data[offset+5:offset+8] == b'\x00\x00\x22':
            info = int.from_bytes(data[offset+18:offset+26], 'big')
            rate, bits = info >> 44, ((info >> 36) & 31) + 1
            if 8000 <= rate <= 192000 and 4 <= bits <= 32:
                positions.append(offset)
        offset += 4


def decode_flac(chunks, fallback_header=None):
    data = b''.join(chunks)
    if not data:
        raise ValueError('Empty FLAC recording')
    if not data.startswith(b'fLaC'):
        if not fallback_header or not fallback_header.startswith(b'fLaC'):
            raise ValueError('FLAC header missing; no valid fallback')
        data = fallback_header + data
    starts = flac_headers(data)
    if not starts or starts[0] != 0:
        raise ValueError('Invalid FLAC STREAMINFO header')
    output = []
    for start, end in zip(starts, starts[1:] + [len(data)]):
        resampler = av.AudioResampler(format='fltp', layout='mono', rate=16000)
        with av.open(BytesIO(data[start:end]), format='flac') as source:
            for frame in source.decode(audio=0):
                for converted in resampler.resample(frame):
                    output.append(converted.to_ndarray().reshape(-1))
        for converted in resampler.resample(None):
            output.append(converted.to_ndarray().reshape(-1))
    if not output:
        raise ValueError('No decodable audio frames')
    return np.concatenate(output).astype(np.float32, copy=False)


def read_audio(path):
    path = Path(path)
    if path.suffix.lower() == '.flac':
        return decode_flac([path.read_bytes()])
    pcm, rate = sf.read(str(path), dtype='float32', always_2d=True)
    mono = pcm.mean(axis=1)
    if rate == 16000:
        return mono
    frame = av.AudioFrame.from_ndarray(mono.reshape(1, -1), format='fltp', layout='mono')
    frame.sample_rate = rate
    resampler = av.AudioResampler(format='fltp', layout='mono', rate=16000)
    result = resampler.resample(frame) + resampler.resample(None)
    return np.concatenate([f.to_ndarray().reshape(-1) for f in result]).astype(np.float32)
