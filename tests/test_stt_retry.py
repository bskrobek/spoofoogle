"""Retry safety: synthetic transcripts, no HA/network/model execution."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import speech_pipeline

class RetryRoutingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)
  self.p=patch.object(speech_pipeline,'ROOT',self.root);self.p.start();self.addCleanup(self.p.stop)
 def test_success_never_retranscribes(self):
  retry=Mock()
  with patch('ha_local_assist.handle',return_value='Gotowe.') as ha,patch.object(speech_pipeline,'_deepseek_answer') as ai:
   self.assertEqual(speech_pipeline.answer('Włącz',retry_transcription=retry),'Gotowe.')
  retry.assert_not_called();ai.assert_not_called();self.assertEqual(ha.call_count,1)
 def test_only_explicit_no_match_can_retry_then_handle_locally(self):
  def handle(text,**kwargs):
   if text=='błąd':kwargs['outcome']['route']='fallback';return None
   return 'Odpowiedź HA'
  retry=Mock(return_value='Jaka jest temperatura w gabinecie?')
  with patch('ha_local_assist.handle',side_effect=handle) as ha,patch.object(speech_pipeline,'_deepseek_answer') as ai:
   self.assertEqual(speech_pipeline.answer('błąd',retry_transcription=retry),'Odpowiedź HA')
  retry.assert_called_once();self.assertEqual(ha.call_count,2);ai.assert_not_called()
 def test_unavailable_disabled_or_unconfirmed_dispatch_never_retries(self):
  for route,response in [('unavailable_fallback',None),('error','Nie potwierdzam.'),('handled_partial','Częściowo.'),('handled_error','Błąd akcji.')]:
   def handle(text,**kwargs):kwargs['outcome']['route']=route;return response
   retry=Mock()
   with patch('ha_local_assist.handle',side_effect=handle),patch.object(speech_pipeline,'_deepseek_answer',return_value='AI'):
    speech_pipeline.answer('Polecenie',retry_transcription=retry)
   retry.assert_not_called()
 def test_unchanged_or_rejected_retry_never_calls_ha_twice(self):
  for candidate in (None,'','błąd'):
   def handle(text,**kwargs):kwargs['outcome']['route']='fallback';return None
   with patch('ha_local_assist.handle',side_effect=handle) as ha,patch.object(speech_pipeline,'_deepseek_answer',return_value='AI'):
    speech_pipeline.answer('błąd',retry_transcription=Mock(return_value=candidate))
   self.assertEqual(ha.call_count,1)
 def test_stop_from_retry_is_not_sent_to_ha_or_ai(self):
  def handle(text,**kwargs):kwargs['outcome']['route']='fallback';return None
  with patch('ha_local_assist.handle',side_effect=handle) as ha,patch.object(speech_pipeline,'_deepseek_answer') as ai:
   self.assertEqual(speech_pipeline.answer('stob',retry_transcription=Mock(return_value='Stop stop')),'')
  self.assertEqual(ha.call_count,1);ai.assert_not_called()

 def test_repaired_timer_is_handled_before_second_ha_call(self):
  def handle(text,**kwargs):kwargs['outcome']['route']='fallback';return None
  with patch('ha_local_assist.handle',side_effect=handle) as ha,patch('mini_timers.handle',side_effect=[None,'Timer ustawiony']) as timer,patch.object(speech_pipeline,'_deepseek_answer') as ai:
   self.assertEqual(speech_pipeline.answer('tajemer',retry_transcription=Mock(return_value='Ustaw timer na 10 sekund')),'Timer ustawiony')
  self.assertEqual(ha.call_count,1);self.assertEqual(timer.call_count,2);ai.assert_not_called()

 def test_general_question_ha_first_then_ai_without_retry(self):
  for question in ('Ile jest dwa plus dwa?', 'Ile wynosi 12 razy 3?',
                   'Ile to jest dwa plus dwa?', 'Ile to jest 3 plus 3?',
                   'Dlaczego niebo jest niebieskie?', 'Co to jest fotosynteza?'):
   events=[]
   def handle(text,**kwargs):
    events.append('ha');kwargs['outcome']['route']='fallback';return None
   retry=Mock()
   with patch('ha_local_assist.handle',side_effect=handle) as ha,patch.object(speech_pipeline,'_deepseek_answer',side_effect=lambda *a,**k: events.append('ai') or 'AI') as ai:
    self.assertEqual(speech_pipeline.answer(question,retry_transcription=retry),'AI')
   self.assertEqual(events,['ha','ai']);ha.assert_called_once();ai.assert_called_once_with(question,history=None);retry.assert_not_called()
 def test_home_and_unclear_text_keep_retry(self):
  for question in ('Jaka jest temperatura w gabinecie?', 'wloncz swatlo', 'ile jest',
                   'Dlaczego lampa nie swieci?', 'Ile jest dwa plus dwa i wyłącz lampę?'):
   def handle(text,**kwargs):kwargs['outcome']['route']='fallback';return None
   retry=Mock(return_value=None)
   with patch('ha_local_assist.handle',side_effect=handle),patch.object(speech_pipeline,'_deepseek_answer',return_value='AI'):
    speech_pipeline.answer(question,retry_transcription=retry)
   retry.assert_called_once()
