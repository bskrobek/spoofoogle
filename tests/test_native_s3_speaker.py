"""Offline encoding/protocol tests: no sockets, synthesis or device playback."""
from io import BytesIO
from pathlib import Path
import math
import struct
import tempfile
import unittest
import wave
import av
import native_s3_speaker as n

class NativeAudioTests(unittest.TestCase):
    def test_processing_prelude_and_ping_never_close_stream(self):
        from unittest.mock import Mock,patch
        from s3_offline import GrpcReader
        writes=[]
        output=type('Recorder',(),{'sendall':lambda self,value:writes.append(value)})()
        event=Mock()
        event.wait.side_effect=[False,True]
        heartbeat=n.ProcessingHeartbeat(output,7)
        heartbeat.stop=event
        with heartbeat:
            pass
        self.assertEqual(len(writes),2)
        self.assertTrue(all(frame[3]==0 for frame in writes))
        parsed=GrpcReader().feed(writes[1][9:])
        self.assertIn(29737259,[number for number,wire,value in parsed[0][1]])

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory(prefix='native_s3_test_')
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.artifacts = Path(cls.temporary.name)
        cls.wav = cls.artifacts / 'deterministic_24000.wav'
        # 3.25 seconds exercises duration changes and messages spanning H2 DATA.
        with wave.open(str(cls.wav), 'wb') as wav:
            wav.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            wav.writeframes(b''.join(struct.pack('<h', int(6000 * math.sin(2*math.pi*440*i/24000)))
                                     for i in range(78000)))
        cls.ogg, cls.duration = n.encode_wav(cls.wav)
        cls.messages = n.build_messages(cls.ogg, cls.duration, 'To jest odpowiedź po polsku: żółć.')

    def audio_fields(self, framed):
        return [v for number,wire,v in n.fields(framed[5:]) if number == n.AUDIO and wire == 2]

    def test_decode_duration_and_granules(self):
        pages = n.ogg_pages(self.ogg)
        self.assertEqual(int.from_bytes(pages[0][pages[0].index(b'OpusHead')+12:pages[0].index(b'OpusHead')+16], 'little'), 24000)
        pre_skip = int.from_bytes(pages[0][pages[0].index(b'OpusHead')+10:pages[0].index(b'OpusHead')+12], 'little')
        final_granule = int.from_bytes(pages[-1][6:14], 'little')
        self.assertAlmostEqual((final_granule-pre_skip)/48000, 3.25, places=5)
        self.assertAlmostEqual(self.duration, 3.25, places=5)
        with av.open(BytesIO(self.ogg)) as container:
            self.assertEqual(container.streams.audio[0].codec_context.name, 'opus')
            self.assertAlmostEqual(sum(f.samples/f.sample_rate for f in container.decode(audio=0)), 3.25, places=5)

    def test_exact_ogg_reconstruction_and_terminal_duration(self):
        extracted = b''.join(v for message in self.messages for audio in self.audio_fields(message)
                             for number,wire,v in n.fields(audio) if number == 1 and wire == 2)
        self.assertEqual(extracted, self.ogg)
        end = self.audio_fields(self.messages[15])[0]
        info = next(v for number,wire,v in n.fields(end) if number == 3)
        seconds = next(v for number,wire,v in n.fields(info) if number == 2 and wire == 5)
        self.assertAlmostEqual(struct.unpack('<f', seconds)[0], 3.25, places=5)

    def test_preserves_controls_and_updates_tts(self):
        original = n.load_reference()
        for index in (0,2,3,4,9,10,11,12,16,17):
            self.assertEqual(self.messages[index], original[index])
        self.assertIn('To jest odpowiedź po polsku: żółć.'.encode(), self.messages[1])
        self.assertNotIn(b"It's 2 PM", self.messages[1])
        for index in (5,6,7,8,13,14):
            old = [(a,b,c) for a,b,c in n.fields(self.audio_fields(original[index])[0]) if a != 1]
            new = [(a,b,c) for a,b,c in n.fields(self.audio_fields(self.messages[index])[0]) if a != 1]
            self.assertEqual(old,new)

    def test_timer_confirmation_keeps_audio_and_execution_metadata(self):
        from native_timer_probe import build_probe,timer_create_envelope
        timer,key=build_probe(timer_id='a'*32)
        remove=timer_create_envelope(n.field(1,2,n.field(1,2,key.encode())),operation=b'timer.REMOVE_TIMER')
        for operation,command in [(timer,b'timer.CREATE_TIMER'),(remove,b'timer.REMOVE_TIMER')]:
            messages=n.build_messages(self.ogg,self.duration,'Timer ustawiony.',timer_operation=operation)
            self.assertEqual(len(messages),18)
            self.assertEqual(messages[:1],self.messages[:1])
            self.assertEqual(messages[2:],self.messages[2:])
            def level(raw,path):
                for number in path:raw=next(v for a,b,v in n.fields(raw) if a==number and b==2)
                return n.fields(raw)
            original=level(self.messages[1][5:],[116159443,2])
            merged=level(messages[1][5:],[116159443,2])
            self.assertEqual([(a,b,v) for a,b,v in original if a!=3],[(a,b,v) for a,b,v in merged if a!=3])
            nodes=[v for a,b,v in merged if a==3 and b==2]
            self.assertEqual([next(v for a,b,v in n.fields(node) if a==1) for node in nodes],[0,8,16])
            names=[]
            for node in nodes:
                op=level(node,[4,2])
                names.append(next(v for a,b,v in op if a==1 and b==2))
            self.assertEqual(names,[command,b'tts.OUTPUT',b'mic.UPDATE'])
            self.assertIn(b'Timer ustawiony.',messages[1])
    def test_invalid_timer_operation_sends_nothing(self):
        writes=[]
        output=type('Recorder',(),{'sendall':lambda self,value:writes.append(value)})()
        with self.assertRaises(ValueError):
            n.send_audio(output,7,self.wav,text='Timer ustawiony.',timer_operation=b'invalid')
        self.assertFalse(writes)

    def test_sender_valid_frames_and_fresh_grpc_lengths(self):
        writes = []
        output = type('Recorder', (), {'sendall': lambda self, value: writes.append(value)})()
        info = n.send_audio(output, 7, self.wav, text='Polska odpowiedź.', ogg_path=self.artifacts/'encoded.ogg')
        self.assertEqual(info['messages'],18)
        raw = bytearray()
        for frame in writes:
            self.assertEqual(int.from_bytes(frame[:3],'big'),len(frame)-9)
            self.assertLessEqual(len(frame)-9,16384)
            self.assertEqual(int.from_bytes(frame[5:9],'big'),7)
            if frame[3] == 0:
                raw.extend(frame[9:])
        self.assertEqual(writes[-1][3:5],bytes((1,5)))
        count = 0
        while raw:
            size = int.from_bytes(raw[1:5],'big')
            self.assertEqual(raw[0],0)
            self.assertGreaterEqual(len(raw),size+5)
            list(n.fields(bytes(raw[5:size+5])))
            del raw[:size+5]
            count += 1
        self.assertEqual(count,18)

if __name__ == '__main__':
    unittest.main()
