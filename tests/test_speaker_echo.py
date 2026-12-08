import json,tempfile,time,unittest,wave
from pathlib import Path
from unittest.mock import patch
from speaker_arbitration import Store,db_path
import speaker_echo

class Sink:
 def __init__(self):self.rows=[]
 def submit(self,row):self.rows.append(row)

class SpeakerEchoTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)/'app';self.root.mkdir()
  (self.root/'linux_network.json').write_text('{}');(self.root/'speaker_arbitration.json').write_text('{"mode":"shadow","echo_guard":true}')
  self.receiver=self.root.parent/'runtime/device_agents/9999aaaabbbbcccc/app';self.receiver.mkdir(parents=True)
  (self.receiver/'linux_network.json').symlink_to(self.root/'linux_network.json')
  self.wav=self.root/'test.wav'
  with wave.open(str(self.wav),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\0\0'*32000)
  self.now=time.time()
 def register(self,text='Nie zrozumiałem, możesz powtórzyć?',source=None):
  sink=Sink()
  with patch.dict(speaker_echo._REPORTERS,{} ,clear=True),patch('speaker_echo.Reporter',return_value=sink):
   speaker_echo.remember(source or self.root,text,self.wav,now=self.now)
  Store(db_path(self.root)).update(sink.rows)
  return sink.rows
 def match(self,text='Możesz powtórzyć?',**kwargs):
  return speaker_echo.match(self.receiver,text,continuation=kwargs.get('continuation',True),speech_start=kwargs.get('start',self.now+.1),speech_end=kwargs.get('end',self.now+1.5))
 def test_registered_reply_is_matched_in_another_speakers_continuation(self):
  rows=self.register()
  self.assertEqual(self.match()['source_speaker_id'],'primary')
  self.assertNotIn('zrozum',json.dumps(rows,ensure_ascii=False))
  self.assertTrue(all(len(h)==32 for h in rows[0]['hashes']))
 def test_explicit_new_question_and_single_word_are_never_filtered(self):
  self.register()
  self.assertIsNone(self.match(continuation=False));self.assertIsNone(self.match('Tak'))
 def test_different_followup_and_outside_playback_window_are_not_filtered(self):
  self.register()
  self.assertIsNone(self.match('Możesz powtórzyć i włączyć lampę w gabinecie?'))
  self.assertIsNone(self.match(start=self.now+10,end=self.now+11))
 def test_same_speaker_and_disabled_guard_are_not_filtered(self):
  self.register(source=self.receiver);self.assertIsNone(self.match())
  (self.root/'speaker_arbitration.json').write_text('{"mode":"shadow","echo_guard":false}')
  self.assertIsNone(self.match())
 def test_missing_or_corrupt_database_fails_open(self):
  self.assertIsNone(self.match());path=db_path(self.root);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'broken')
  self.assertIsNone(self.match())

import test_native_continuation as native_tests
from types import SimpleNamespace
import native_engine

class EchoEngineTests(unittest.TestCase):
 setUp=native_tests.NativeContinuationTests.setUp
 fake_sapi=staticmethod(native_tests.NativeContinuationTests.fake_sapi)
 fake_send=staticmethod(native_tests.NativeContinuationTests.fake_send)
 report=native_tests.NativeContinuationTests.report
 assert_terminal_frames=native_tests.NativeContinuationTests.assert_terminal_frames
 def test_echo_ends_quietly_before_agent_tts_and_memory_changes(self):
  self.vad.return_value=[{'start':0,'end':16000}]
  self.engine.model.transcribe.return_value=([SimpleNamespace(text='Możesz powtórzyć?')],None)
  with patch('native_engine.match_speaker_echo',return_value={'source_speaker_id':'primary'}):
   self.engine.continuation(self.request,self.output,self.stream,0)
  self.answer.assert_not_called();self.sapi.assert_not_called();self.send_audio.assert_not_called()
  self.assert_terminal_frames();self.assertEqual(self.report()['quiet_end_reason'],'assistant playback echo')
  self.assertEqual(self.engine.memory.messages(),self.previous)
 def test_stop_bypasses_echo_filter(self):
  self.vad.return_value=[{'start':0,'end':16000}]
  self.engine.model.transcribe.return_value=([SimpleNamespace(text='STOP')],None)
  with patch('native_engine.match_speaker_echo') as match:
   self.engine.continuation(self.request,self.output,self.stream,0)
  match.assert_not_called();self.assertEqual(self.report()['quiet_end_reason'],'conversation end command')

 def test_echo_detected_on_retry_is_also_quietly_suppressed(self):
  self.vad.return_value=[{'start':0,'end':16000}]
  self.engine.model.transcribe.side_effect=[([SimpleNamespace(text='Niejasny tekst')],None),([SimpleNamespace(text='Możesz powtórzyć?')],None)]
  def answer_with_retry(question,**kwargs):
   kwargs['retry_transcription']()
   raise AssertionError('Echo must not reach agent response')
  self.answer.side_effect=answer_with_retry
  with patch('native_engine.match_speaker_echo',side_effect=[None,{'source_speaker_id':'primary'}]):
   self.engine.continuation(self.request,self.output,self.stream,0)
  self.assertEqual(self.report()['quiet_end_reason'],'assistant playback echo')
  self.sapi.assert_not_called();self.send_audio.assert_not_called()

 def test_late_arbitration_decision_after_stt_skips_agent_and_response(self):
  self.vad.return_value=[{'start':0,'end':16000}]
  self.engine.model.transcribe.return_value=([SimpleNamespace(text='Ile to dwa plus dwa?')],None)
  with patch('native_engine.recheck_arbitration',side_effect=[{'action':'allow'},{'action':'suppress','winner':'primary'}]):
   self.engine.question(self.request,self.output,self.stream,0)
  self.answer.assert_not_called();self.sapi.assert_not_called();self.send_audio.assert_not_called()
  self.assertEqual(self.report()['quiet_end_reason'],'speaker arbitration lost')
  self.assertEqual(self.report()['arbitration_winner'],'primary')
  self.assertEqual(self.engine.memory.messages(),self.previous)
 def test_selection_recheck_before_decode_can_skip_model_entirely(self):
  with patch('native_engine.recheck_arbitration',return_value={'action':'suppress','winner':'primary'}):
   self.engine.question(self.request,self.output,self.stream,0)
  self.decode.assert_not_called();self.engine.model.transcribe.assert_not_called()
  self.answer.assert_not_called();self.assertEqual(self.report()['quiet_end_reason'],'speaker arbitration lost')
