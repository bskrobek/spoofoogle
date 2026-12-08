import numpy as np
import unittest
from streaming_voice_activity import SpeechActivity


class StreamingSpeechTests(unittest.TestCase):
    def test_loud_noise_does_not_reset_speech_end(self):
        calls=[]
        def detector(pcm,**kwargs):
            calls.append(len(pcm))
            return [{'start':0,'end':8000}]
        activity=SpeechActivity(detector)
        activity.feed(np.ones(16000,dtype='float32')*.1)
        trailing=activity.feed(np.ones(16000,dtype='float32')*.1)
        self.assertTrue(activity.voiced)
        self.assertAlmostEqual(trailing,1.5)
        self.assertEqual(calls,[16000,32000])

    def test_noise_without_detected_speech_is_not_voice(self):
        activity=SpeechActivity(lambda *args,**kwargs:[])
        self.assertEqual(activity.feed(np.ones(16000,dtype='float32')*.1),0)
        self.assertFalse(activity.voiced)
