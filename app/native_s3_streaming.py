"""Opt-in incremental Piper PCM -> Ogg/Opus -> S3, awaiting per-firmware acceptance.

Preserves the existing control envelope, renumbers audio messages and sends final
duration only when synthesis ends. Never falls back after partial delivery.
"""
import math,struct,time
import av
import numpy as np
from native_s3_speaker import AUDIO,rewrite,update_text
from cast_offline_reference_sender import load_reference,canonical_frame
from voice_agent_budget import check_cancelled

class Sender:
    def __init__(self,output,stream,text,processing_started):
        self.output=output;self.stream=stream;self.sequence=3;self.pending=bytearray()
        self.reference=[message[5:] for message in load_reference()]
        self.reference[1]=update_text(self.reference[1],text)
        self.pages=0;self.audio_messages=0;self.failed=False;self.finished=False;self.processing_started=processing_started
        self.started=time.monotonic();self.first_audio_seconds=None

    def emit(self,message,numbered=False):
        check_cancelled()
        if numbered:
            number=self.sequence;self.sequence+=1
            message=rewrite(message,lambda n,w,v:number if n==5 and w==0 else None)
        framed=b'\0'+len(message).to_bytes(4,'big')+message
        for offset in range(0,len(framed),16384):self.output.sendall(canonical_frame(0,self.stream,framed[offset:offset+16384]))

    def audio(self,index,data):
        message=rewrite(self.reference[index],lambda n,w,v:rewrite(v,lambda a,b,c:data if a==1 and b==2 else None) if n==AUDIO and w==2 else None)
        self.emit(message,numbered=True);self.audio_messages+=1

    def write(self,data):
        if self.failed:return len(data)
        self.pending.extend(data)
        while len(self.pending)>=27:
            if self.pending[:4]!=b'OggS':raise ValueError('Invalid streamed Ogg page')
            segments=self.pending[26]
            if len(self.pending)<27+segments:break
            size=27+segments+sum(self.pending[27:27+segments])
            if len(self.pending)<size:break
            page=bytes(self.pending[:size]);del self.pending[:size]
            if self.pages==0:
                if b'OpusHead' not in page:raise ValueError('Missing Opus header')
                for message in self.reference[1 if self.processing_started else 0:5]:self.emit(message)
                self.audio(5,page)
            elif self.pages==1:
                if b'OpusTags' not in page:raise ValueError('Missing Opus tags')
                self.audio(6,page)
            elif self.pages==2:
                self.audio(7,page);self.first_audio_seconds=time.monotonic()-self.started
                self.audio(8,b'')
                for message in self.reference[9:13]:self.emit(message,numbered=True)
            else:self.audio(13,page)
            self.pages+=1
        if len(self.pending)>65536:raise ValueError('Streamed Ogg buffer exceeds bound')
        return len(data)

    def finish(self,duration):
        if self.finished:raise ValueError('Stream already finished')
        if self.pending or self.pages<3:raise ValueError('Incomplete streamed Opus')
        self.audio(14,b'')
        end=rewrite(self.reference[15],lambda n,w,v:rewrite(v,lambda a,b,c:rewrite(c,lambda x,y,z:struct.pack('<f',duration) if x==2 and y==5 else None) if a==3 and b==2 else None) if n==AUDIO and w==2 else None)
        self.emit(end,numbered=True);self.emit(self.reference[16],numbered=True);self.emit(self.reference[17])
        self.output.sendall(canonical_frame(1,self.stream,flags=5));self.finished=True

def send_chunks(output,stream,chunks,*,text,processing_started=False,on_duration=None):
    sender=Sender(output,stream,text,processing_started);duration=0.;source_rate=None
    target=av.open(sender,mode='w',format='ogg',options={'page_duration':'100000','flush_packets':'1'})
    try:
        encoder=target.add_stream('libopus',rate=24000);encoder.layout='mono';encoder.bit_rate=48000
        resampler=av.AudioResampler(format='flt',layout='mono',rate=24000)
        iterator=iter(chunks)
        while True:
            check_cancelled()
            try:pcm,rate=next(iterator)
            except StopIteration:break
            check_cancelled()
            pcm=np.asarray(pcm,dtype='float32')
            if pcm.ndim!=1 or not len(pcm) or not np.all(np.isfinite(pcm)):raise ValueError('Invalid streamed PCM')
            if type(rate) is not int or rate not in (16000,22050,24000,44100,48000):raise ValueError('Invalid streamed sample rate')
            if source_rate is not None and rate!=source_rate:raise ValueError('Sample rate changed during speech')
            source_rate=rate;duration+=len(pcm)/rate
            if not 0<duration<180 or not math.isfinite(duration):raise ValueError('Streamed speech exceeds bound')
            if on_duration is not None:on_duration(duration)
            for start in range(0,len(pcm),4096):
                check_cancelled()
                frame=av.AudioFrame.from_ndarray(np.ascontiguousarray(pcm[start:start+4096].reshape(1,-1)),format='flt',layout='mono');frame.sample_rate=rate
                for converted in resampler.resample(frame):
                    for packet in encoder.encode(converted):target.mux(packet)
        if not duration:raise ValueError('Empty streamed speech')
        for converted in resampler.resample(None):
            for packet in encoder.encode(converted):target.mux(packet)
        for packet in encoder.encode(None):target.mux(packet)
        target.close();sender.finish(duration)
        return {'duration':round(duration,4),'pages':sender.pages,'audio_messages':sender.audio_messages,
                'first_audio_submission_seconds':round(sender.first_audio_seconds,4)}
    except Exception:
        sender.failed=True
        raise
    finally:
        try:target.close()
        except Exception:pass
        close=getattr(chunks,'close',None)
        if callable(close):close()
