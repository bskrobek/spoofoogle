"""Regression tests using generated FLAC, never recordings from the microphone."""
from io import BytesIO
from unittest.mock import patch
import unittest

import av
import numpy as np

from s3_offline import OfflineS3, Turn
from streaming_voice_activity import SpeechActivity


def flac(rate=16000, channels=2, seconds=2):
    count=int(rate*seconds)
    signal=(np.sin(np.arange(count)*2*np.pi*220/rate)*9000).astype('int16')
    samples=np.repeat(signal,channels).reshape(1,-1)
    memory=BytesIO()
    with av.open(memory,mode='w',format='flac') as container:
        stream=container.add_stream('flac',rate=rate)
        stream.layout='stereo' if channels==2 else 'mono'
        for offset in range(0,count,1024):
            frame=av.AudioFrame.from_ndarray(samples[:,offset*channels:(offset+1024)*channels],
                format='s16',layout=stream.layout.name)
            frame.sample_rate=rate
            for packet in stream.encode(frame): container.mux(packet)
        for packet in stream.encode(None):container.mux(packet)
    raw=memory.getvalue()
    position=4
    while True:
        last=bool(raw[position]&128)
        size=int.from_bytes(raw[position+1:position+4],'big')
        position+=4+size
        if last:break
    return raw[:position],raw[position:]


class EndpointTests(unittest.TestCase):
    def feed(self,rate,channels):
        header,data=flac(rate,channels,seconds=3)
        seen=[]
        def detector(pcm,**kwargs):
            seen.append(pcm.copy())
            # Synthetic detector represents speech ending at 1 second.
            return [{'start':0,'end':min(16000,len(pcm))}]
        activity=SpeechActivity(detector)
        now=[100.]
        server=OfflineS3(header,lambda *args:None,speech_stop=True,clock=lambda:now[0])
        turn=Turn()
        with patch('streaming_voice_activity.SpeechActivity',return_value=activity):
            for offset in range(0,len(data),700):
                now[0]+=0.02
                server._audio(turn,data[offset:offset+700])
        return server,turn,activity,seen,now

    def test_stereo_flac_has_one_sample_clock_and_valid_mono_float(self):
        _,turn,activity,seen,_=self.feed(16000,2)
        self.assertEqual(turn.source_channels,2)
        self.assertEqual(turn.source_sample_rate,16000)
        self.assertTrue(seen)
        # The FLAC parser buffers its final packet; nevertheless it must never
        # report ~6 seconds of PCM for 3 seconds of stereo source audio.
        self.assertGreater(activity.samples,16000*2)
        self.assertLessEqual(activity.samples,16000*3)
        self.assertEqual(seen[-1].ndim,1)
        self.assertEqual(seen[-1].dtype,np.float32)
        self.assertLessEqual(float(np.abs(seen[-1]).max()),1)
        self.assertTrue(turn.voiced)

    def test_mono_and_stereo_have_identical_sample_duration(self):
        mono=self.feed(16000,1)[2]
        stereo=self.feed(16000,2)[2]
        self.assertEqual(mono.samples,stereo.samples)

    def test_other_source_rate_is_resampled_for_same_vad_clock(self):
        _,turn,activity,seen,_=self.feed(24000,2)
        self.assertEqual(turn.source_sample_rate,24000)
        self.assertGreater(activity.samples,16000*2)
        self.assertLessEqual(activity.samples,16000*3)
        self.assertTrue(turn.voiced)

    def test_detected_silence_finishes_without_reducing_capture_limit(self):
        server,turn,activity,_,now=self.feed(16000,2)
        turn.started=now[0]-3.0
        turn.last_audio=now[0]
        server.turns[1]=turn
        self.assertEqual(server.capture_limit,5)
        self.assertGreater(now[0]-turn.last_voice,.65)
        with patch.object(server,'finish') as finish:
            server.tick()
        finish.assert_called_once_with(1,'speech followed by silence')


if __name__=='__main__':unittest.main()
