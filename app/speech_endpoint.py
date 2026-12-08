"""Optional relative-energy endpoint; VAD remains the independent speech gate.

Uses a stable three-window reference so one click cannot set the speech level.
Default transport mode observes this decision without ending the recording.
"""
import math
import numpy as np

class RelativeEndpoint:
    def __init__(self):
        self.pending=np.empty(0,dtype='float32')
        self.strongest=[]
        self.reference=0.
        self.speech_windows=0
        self.quiet_windows=0

    def feed(self,pcm):
        samples=np.concatenate((self.pending,pcm))
        complete=len(samples)//1600
        for frame in samples[:complete*1600].reshape(-1,1600):
            rms=math.sqrt(float(np.mean(frame.astype('float64')**2)))
            self.strongest=sorted([*self.strongest,rms],reverse=True)[:3]
            if len(self.strongest)<3:continue
            self.reference=self.strongest[1]
            if self.reference<1e-4:
                self.quiet_windows=0
                continue
            if rms>=self.reference*.5:self.speech_windows+=1
            self.quiet_windows=self.quiet_windows+1 if rms<self.reference*.3 else 0
        self.pending=samples[complete*1600:].copy()

    def finished(self,silence):
        return self.speech_windows>=3 and self.quiet_windows>=math.ceil(max(.6,silence)*10-1e-9)
