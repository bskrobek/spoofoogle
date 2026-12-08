"""Local SAPI -> Ogg/Opus -> native S3. No sockets or Cast dependencies.

Uses the device-tested historical control envelope. The public envelope has sanitized session metadata. Word-alignment metadata
is historical; this sanitized variant needs a physical device test.
"""
from pathlib import Path
from io import BytesIO
import math
import struct
import threading
import time
import av
from audit_wire import fields
from cast_offline_reference_sender import ROOT, load_reference, canonical_frame

AUDIO = 28599812
SPEECH_TYPE = b'assistant.api.client_op.SpeechOutputArgs'


class ProcessingHeartbeat:
    """Send the recorded processing prelude early, then nonterminal S3 pings."""
    def __init__(self,output,stream):
        self.output,self.stream=output,stream
        self.stop=threading.Event()
        self.error=None
        self.pings=0

    def __enter__(self):
        self.output.sendall(canonical_frame(0,self.stream,load_reference()[0]))
        def pulse():
            while not self.stop.wait(2):
                value=field(1,0,0)+field(2,0,int(time.time()*1000))
                body=field(5,0,0)+field(29737259,2,value)
                message=b'\0'+len(body).to_bytes(4,'big')+body
                try:
                    self.output.sendall(canonical_frame(0,self.stream,message))
                    self.pings+=1
                except Exception as error:
                    self.error=error
                    break
        self.thread=threading.Thread(target=pulse,name='native-processing-ping',daemon=True)
        self.thread.start()
        return self

    def __exit__(self,kind,error,traceback):
        self.stop.set()
        self.thread.join(timeout=3)
        if kind is None and self.error is not None:
            raise self.error

def vi(value):
    result = bytearray()
    while value > 127:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)

def field(number, wire, value):
    tag = vi((number << 3) | wire)
    if wire == 0:
        return tag + vi(value)
    return tag + (vi(len(value)) if wire == 2 else b'') + value

def rewrite(data, callback):
    # Preserve original bytes for every field callback does not replace.
    result, pos = bytearray(), 0
    for number, wire, value in fields(data):
        encoded = field(number, wire, value)
        replacement = callback(number, wire, value)
        result.extend(encoded if replacement is None else field(number, wire, replacement))
        pos += len(encoded)
    return bytes(result)

def update_text(data, text):
    changed = 0
    def visit(raw, depth=0):
        nonlocal changed
        if depth > 14:
            return raw
        try:
            parsed = list(fields(raw))
        except ValueError:
            return raw
        if any(n == 1 and w == 2 and v == SPEECH_TYPE for n,w,v in parsed):
            changed += 1
            return rewrite(raw, lambda n,w,v: rewrite(v, lambda a,b,c: text.encode('utf-8') if a == 1 and b == 2 else None)
                           if n == 2 and w == 2 else None)
        return rewrite(raw, lambda n,w,v: visit(v, depth+1) if w == 2 else None)
    result = visit(data)
    if changed != 1:
        raise ValueError('expected exactly one typed SpeechOutputArgs')
    return result

def encode_wav(wav_path):
    """24 kHz mono input declaration; Ogg granules are muxed at Opus's 48 kHz clock."""
    buffer = BytesIO()
    with av.open(str(wav_path)) as source, av.open(buffer, mode='w', format='ogg') as target:
        stream = target.add_stream('libopus', rate=24000)
        stream.layout = 'mono'
        stream.bit_rate = 48000
        resampler = av.AudioResampler(format='flt', layout='mono', rate=24000)
        for frame in source.decode(audio=0):
            for converted in resampler.resample(frame):
                for packet in stream.encode(converted):
                    target.mux(packet)
        for converted in resampler.resample(None):
            for packet in stream.encode(converted):
                target.mux(packet)
        for packet in stream.encode(None):
            target.mux(packet)
    ogg = buffer.getvalue()
    with av.open(BytesIO(ogg)) as check:
        duration = sum(f.samples / f.sample_rate for f in check.decode(audio=0))
    if not 0 < duration < 180 or not math.isfinite(duration):
        raise ValueError('speech duration outside supported 0..180 seconds')
    return ogg, duration

def ogg_pages(ogg):
    pos, pages = 0, []
    while pos < len(ogg):
        if ogg[pos:pos+4] != b'OggS' or len(ogg)-pos < 27:
            raise ValueError('invalid Ogg page')
        count = ogg[pos+26]
        end = pos + 27 + count + sum(ogg[pos+27:pos+27+count])
        if end > len(ogg):
            raise ValueError('truncated Ogg page')
        pages.append(ogg[pos:end])
        pos = end
    return pages

def with_timer_confirmation(speech_message,timer_message):
    """Keep the recorded three-node execution graph: timer, TTS, mic update.

    Reuse the optional ENABLE_SIMPLE_STOP slot for speech; retain all node IDs,
    dependency metadata and audio output identifiers. No extra response batch.
    Device execution order still needs verification on hardware.
    """
    def body(message):
        if message[:1]!=b'\0' or len(message)<5 or int.from_bytes(message[1:5],'big')!=len(message)-5:
            raise ValueError('Expected one uncompressed gRPC message')
        return message[5:]
    def find(raw,names,depth=0):
        if depth>14:return []
        try:items=fields(raw)
        except ValueError:return []
        if any(n==1 and w==2 and v in names for n,w,v in items):return [raw]
        return [item for n,w,v in items if w==2 for item in find(v,names,depth+1)]
    speech=body(speech_message);timer=body(timer_message)
    timer_ops=find(timer,{b'timer.CREATE_TIMER',b'timer.REMOVE_TIMER'})
    speech_ops=find(speech,{b'tts.OUTPUT'})
    if len(timer_ops)!=1 or len(speech_ops)!=1:raise ValueError('Expected one timer and one speech operation')
    changed=[]
    def visit(raw,depth=0):
        if depth>14:return raw
        try:items=fields(raw)
        except ValueError:return raw
        if (1,2,b'tts.OUTPUT') in items:
            changed.append('timer');return timer_ops[0]
        if (1,2,b'device.ENABLE_SIMPLE_STOP') in items:
            changed.append('speech');return speech_ops[0]
        return rewrite(raw,lambda n,w,v:visit(v,depth+1) if w==2 else None)
    result=visit(speech)
    if sorted(changed)!=['speech','timer']:raise ValueError('Expected exactly two operation slots')
    return b'\0'+len(result).to_bytes(4,'big')+result


def build_messages(ogg, duration, text=None, timer_operation=None):
    messages = [m[5:] for m in load_reference()]
    pages = ogg_pages(ogg)
    if len(pages) < 3 or b'OpusHead' not in pages[0] or b'OpusTags' not in pages[1]:
        raise ValueError('expected separate Opus headers and audio pages')
    rest = b''.join(pages[2:])
    chunks = pages[:2] + [rest[len(rest)*i//4:len(rest)*(i+1)//4] for i in range(4)]
    data_indices = [5, 6, 7, 8, 13, 14]  # original messages54,55,56,57,62,63
    for index, chunk in zip(data_indices, chunks):
        messages[index] = rewrite(messages[index], lambda n,w,v: rewrite(v, lambda a,b,c: chunk if a == 1 and b == 2 else None)
                                  if n == AUDIO and w == 2 else None)
    # Final AudioOutput metadata uses protobuf fixed32 float seconds, not samples.
    messages[15] = rewrite(messages[15], lambda n,w,v: rewrite(v, lambda a,b,c: rewrite(c, lambda x,y,z: struct.pack('<f', duration) if x == 2 and y == 5 else None)
                           if a == 3 and b == 2 else None) if n == AUDIO and w == 2 else None)
    if text is not None:
        messages[1] = update_text(messages[1], text)
    framed=[b'\0' + len(m).to_bytes(4, 'big') + m for m in messages]
    if timer_operation is not None:framed[1]=with_timer_confirmation(framed[1],timer_operation)
    return framed

def send_audio(output, stream, wav_path, *, text=None, finish=True, ogg_path=None, processing_started=False, timer_operation=None):
    ogg, duration = encode_wav(wav_path)
    messages = build_messages(ogg, duration, text, timer_operation=timer_operation)
    if processing_started:
        messages=messages[1:]  # Already delivered by ProcessingHeartbeat.
    if ogg_path is not None:
        Path(ogg_path).write_bytes(ogg)
    for message in messages:
        for offset in range(0, len(message), 16384):
            output.sendall(canonical_frame(0, stream, message[offset:offset+16384]))
    if finish:
        output.sendall(canonical_frame(1, stream, flags=5))
    return {'duration': duration, 'ogg_bytes': len(ogg), 'messages': len(messages)}
