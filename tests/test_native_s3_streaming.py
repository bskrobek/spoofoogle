from io import BytesIO
import struct,unittest
import av
import numpy as np
from native_s3_streaming import send_chunks
from native_s3_speaker import AUDIO,fields
from s3_offline import GrpcReader
from voice_agent_budget import cancellation_scope,VoiceTurnCancelled

class StreamedNativeTests(unittest.TestCase):
    def setUp(self):
        self.frames=[]
        self.output=type('Output',(),{'sendall':lambda _,frame:self.frames.append(frame)})()

    def messages(self):
        reader=GrpcReader();result=[]
        for frame in self.frames:
            if frame[3]==0:result.extend(parsed for _,parsed in reader.feed(frame[9:]))
        self.assertFalse(reader.pending)
        return result

    def ogg(self):
        return b''.join(value for message in self.messages() for n,w,audio in message if n==AUDIO and w==2
            for number,wire,value in fields(audio) if number==1 and wire==2)

    def test_audio_is_sent_before_synthesis_iterator_is_exhausted(self):
        pcm=np.sin(np.arange(16000)*2*np.pi*440/16000).astype('float32')*.1
        def chunks():
            yield pcm,16000
            self.assertGreater(len(self.ogg()),200)  # real encoded pages, not only the two headers
            yield pcm,16000
        result=send_chunks(self.output,3,chunks(),text='Pierwsze zdanie. Drugie zdanie.')
        with av.open(BytesIO(self.ogg())) as source:
            duration=sum(frame.samples/frame.sample_rate for frame in source.decode(audio=0))
        self.assertAlmostEqual(duration,2,places=3)
        self.assertEqual(result['duration'],2)
        self.assertEqual(self.frames[-1][3],1)
        self.assertEqual(sum(frame[3]==1 for frame in self.frames),1)
        sequence=[value for message in self.messages() if any(n==AUDIO for n,_,_ in message)
            for n,w,value in message if n==5 and w==0]
        self.assertEqual(sequence,list(range(3,3+len(sequence))))

    def test_terminal_duration_uses_generated_audio_and_22050_hz_is_supported(self):
        pcm=np.zeros(22050,dtype='float32')
        send_chunks(self.output,7,[(pcm,22050)],text='Test')
        ends=[audio for message in self.messages() for n,w,audio in message if n==AUDIO and w==2
            if any(a==2 and b==0 and c==1 for a,b,c in fields(audio))]
        self.assertEqual(len(ends),1)
        info=next(v for n,w,v in fields(ends[0]) if n==3)
        seconds=next(v for n,w,v in fields(info) if n==2 and w==5)
        self.assertAlmostEqual(struct.unpack('<f',seconds)[0],1)

    def test_cancelled_turn_never_finishes_or_replays_audio(self):
        cancelled=[False]
        def chunks():
            yield np.zeros(16000,dtype='float32'),16000
            cancelled[0]=True
            yield np.zeros(16000,dtype='float32'),16000
        with cancellation_scope(lambda:cancelled[0]),self.assertRaises(VoiceTurnCancelled):
            send_chunks(self.output,3,chunks(),text='Test')
        self.assertFalse(any(frame[3]==1 for frame in self.frames))

    def test_empty_audio_never_sends_success_trailer(self):
        with self.assertRaises(ValueError):send_chunks(self.output,3,[],text='Test')
        self.assertFalse(any(frame[3]==1 for frame in self.frames))

    def test_invalid_audio_is_rejected(self):
        with self.assertRaises(ValueError):send_chunks(self.output,3,[(np.array([float('nan')],dtype='float32'),16000)],text='Test')
        self.assertFalse(any(frame[3]==1 for frame in self.frames))
