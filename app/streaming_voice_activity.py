"""Sample-clock speech endpointing using the already installed local Silero VAD."""
import numpy as np
from collections import deque
from faster_whisper.vad import get_speech_timestamps,VadOptions
from speech_endpoint import RelativeEndpoint


class SpeechActivity:
    def __init__(self,detector=get_speech_timestamps):
        self.detector=detector
        self.chunks=[]
        self.samples=0
        self.last_check=0
        self.voiced=False
        self.last_speech_end=0
        self.first_speech_start=None
        self.window=deque()
        self.window_samples=0
        self.vad_calls=0
        self.vad_samples_processed=0
        self.overflow=False
        self.relative=RelativeEndpoint()
        self.shadow_endpoint_sample=None

    def feed(self,pcm):
        pcm=np.asarray(pcm,dtype='float32').reshape(-1)
        if not np.all(np.isfinite(pcm)):raise ValueError('Non-finite speech samples')
        if len(pcm)>16000:
            trailing=0
            for start in range(0,len(pcm),16000):trailing=self.feed(pcm[start:start+16000])
            return trailing
        if self.samples+len(pcm)>16000*16:
            self.overflow=True
            return 0
        self.chunks.append(pcm)
        self.samples+=len(pcm)
        self.relative.feed(pcm)
        self.window.append(pcm)
        self.window_samples+=len(pcm)
        while self.window_samples>32000:
            excess=self.window_samples-32000
            head=self.window.popleft()
            removed=min(excess,len(head))
            if removed<len(head):self.window.appendleft(head[removed:])
            self.window_samples-=removed
        if self.samples-self.last_check>=3200:
            self.last_check=self.samples
            offset=self.samples-self.window_samples
            self.vad_calls+=1
            self.vad_samples_processed+=self.window_samples
            regions=self.detector(np.concatenate(self.window),sampling_rate=16000,
                vad_options=VadOptions(threshold=0.5,min_speech_duration_ms=180,
                    min_silence_duration_ms=250,speech_pad_ms=120))
            if regions:
                self.voiced=True
                if self.first_speech_start is None:self.first_speech_start=offset+int(regions[0]['start'])
                self.last_speech_end=max(self.last_speech_end,offset+min(self.window_samples,int(regions[-1]['end'])))
        return (self.samples-self.last_speech_end)/16000 if self.voiced else 0

    def background_endpoint(self,silence):
        eligible=not self.overflow and self.voiced and self.samples>=16000 and self.relative.finished(silence)
        if eligible and self.shadow_endpoint_sample is None:self.shadow_endpoint_sample=self.samples
        return eligible

    def diagnostics(self):
        return {'vad_calls':self.vad_calls,'vad_samples_processed':self.vad_samples_processed,
                'vad_window_samples':self.window_samples,'sample_limit_reached':self.overflow,
                'background_endpoint_seconds':None if self.shadow_endpoint_sample is None else round(self.shadow_endpoint_sample/16000,3),
                'background_reference_rms':round(self.relative.reference,6)}
