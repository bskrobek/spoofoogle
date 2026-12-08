import threading,time,unittest
from unittest.mock import Mock,patch
from conversation_end import matches
from s3_offline import OfflineS3,Turn,_vi,_grpc
from cast_offline_reference_sender import canonical_frame
from h2.connection import H2Connection
from h2.config import H2Configuration

class ConversationEndTests(unittest.TestCase):
 def setUp(self):
  from speech_preferences import DEFAULTS
  p=patch('s3_offline.load_speech_preferences',return_value=DEFAULTS.copy());p.start();self.addCleanup(p.stop)
 def test_only_complete_standalone_phrases_end_conversation(self):
  for text in ('KONIEC!','STOP.','DZIĘKUJĘ','dziekuje','Dzięki, to wszystko.','Proszę zakończ rozmowę.'):
   self.assertTrue(matches(text),text)
  for text in ('stop muzyka','zatrzymaj muzykę','dziękuję, a jaka jest temperatura?',
      'co znaczy słowo koniec','nie kończ rozmowy','koniec świata','wyłącz światło',''):
   self.assertFalse(matches(text),text)
 def test_followup_no_speech_closes_after_four_seconds(self):
  now=[104.1];server=OfflineS3(b'',lambda *a:None,clock=lambda:now[0])
  server.turns[1]=Turn(started=100,last_audio=104,followup=True)
  server.finish=Mock();server.tick()
  server.finish.assert_called_once_with(1,'followup silence limit')
 def test_active_followup_is_not_cut_by_shorter_silence_window(self):
  server=OfflineS3(b'',lambda *a:None,clock=lambda:104.1,speech_stop=True)
  server.turns[1]=Turn(started=100,last_audio=104,last_voice=104,voiced=True,followup=True)
  server.finish=Mock();server.tick();server.finish.assert_not_called()
 def test_end_silence_threshold_is_faster_but_keeps_short_pauses(self):
  now=[101.4];server=OfflineS3(b'',lambda *a:None,clock=lambda:now[0],speech_stop=True)
  server.turns[1]=Turn(started=100,last_audio=101.4,last_voice=101,voiced=True)
  server.finish=Mock();server.tick();server.finish.assert_not_called()
  now[0]=101.55;server.turns[1].last_audio=101.55;server.tick()
  server.finish.assert_called_once_with(1,'speech followed by silence')
 def test_transport_does_not_reopen_followup_but_accepts_next_wake(self):
  calls=[];now=[100.]
  def callback(request,output,stream,sequence):
   calls.append(stream)
   if len(calls)==1:output.end_conversation()
   output.sendall(canonical_frame(0,stream,_grpc(b'\x08\x01')))
   output.sendall(canonical_frame(1,stream,flags=5))
  server=OfflineS3(b'',callback,on_continuation=callback,clock=lambda:now[0],start_worker=lambda f:f())
  client=H2Connection(config=H2Configuration(client_side=True,header_encoding='utf-8'))
  client.initiate_connection();server.receive_local(client.data_to_send())
  def field(number,value=b''):return _vi((number<<3)|2)+_vi(len(value))+value
  def send(stream,wake):
   client.send_headers(stream,[(':method','POST'),(':scheme','https'),(':authority','local'),(':path','/s3')])
   client.send_data(stream,_grpc(field(116159442)))
   if wake:client.send_data(stream,_grpc(field(62724734)))
   client.send_data(stream,_grpc(field(293101,b'\x0a\x01x')))
   server.receive_local(client.data_to_send())
  send(1,True);server.finish(1,'test');server.tick();client.receive_data(server.local.data_to_send())
  self.assertTrue(server.conversation_ended);self.assertFalse(server.voice_completed)
  send(3,False);server.tick();client.receive_data(server.local.data_to_send())
  self.assertEqual(calls,[1]);self.assertTrue(server.turns[3].closing)
  now[0]+=2;send(5,True)
  self.assertFalse(server.conversation_ended);self.assertTrue(server.turns[5].saw_wake)
  server.finish(5,'test');server.tick()
  self.assertEqual(calls,[1,5]);self.assertTrue(server.voice_completed)
 def test_codex_context_reset_is_deferred_without_model_call(self):
  import codex_session
  session=Mock()
  with patch.object(codex_session,'_session',session):codex_session.clear_context()
  self.assertTrue(session.reset_on_next_turn);session.new_thread.assert_not_called()

class InitialListeningTests(unittest.TestCase):
 def test_initial_silence_is_bounded_but_active_speech_is_not_cut(self):
  server=OfflineS3(b'',lambda *a:None,clock=lambda:104.1,speech_stop=True)
  server.turns[1]=Turn(started=100,last_audio=104,saw_wake=True)
  server.finish=Mock();server.tick()
  server.finish.assert_called_once_with(1,'initial speech start timeout')
  server.finish.reset_mock();server.turns[1].voiced=True;server.turns[1].last_voice=104
  server.tick();server.finish.assert_not_called()
 def test_initial_wait_keeps_first_four_seconds(self):
  server=OfflineS3(b'',lambda *a:None,clock=lambda:103.9,speech_stop=True)
  server.turns[1]=Turn(started=100,last_audio=103.9,saw_wake=True)
  server.finish=Mock();server.tick();server.finish.assert_not_called()

class RepeatedEndCommandTests(unittest.TestCase):
 def test_repeated_commands_end_but_extra_questions_do_not(self):
  for text in ('Stop. Stop.','STOP STOP STOP','Koniec, koniec!','Dziękuję, dziękuję.'):
   self.assertTrue(matches(text),text)
  for text in ('Stop stop muzyka','Stop stop a jaka temperatura','Co znaczy stop stop','Dziękuję dziękuję a jaka jest temperatura?'):
   self.assertFalse(matches(text),text)
 def test_custom_phrases_are_respected(self):
  self.assertTrue(matches('Dosyć dosyć',['dosyć']))
  self.assertFalse(matches('Stop stop',['dosyć']))
