import tempfile,threading,time,unittest,json
from pathlib import Path
from unittest.mock import Mock,patch
from mini_timers import Store,Runtime,parse,panel_action,silence_for_stop
class TimerStoreTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'app';self.root.mkdir();self.store=Store(self.root)
 def test_persistence_and_single_claim(self):
  key=self.store.add(5,'Makaron',now=100)
  self.assertIsNone(self.store.claim(104))
  self.assertEqual(Store(self.root).claim(105)['id'],key)
  self.assertIsNone(self.store.claim(106))
  self.store.finish(key,'completed')
  self.assertEqual(self.store.list()[0]['state'],'completed')
 def test_restart_keeps_pending_but_does_not_replay_uncertain_ring(self):
  key=self.store.add(10,now=100);other=self.store.add(50,now=100)
  self.store.claim(110);self.store.recover(120)
  states={r['id']:r['state'] for r in self.store.list()}
  self.assertEqual(states[key],'interrupted');self.assertEqual(states[other],'pending')
 def test_old_overdue_is_missed_recent_overdue_can_ring(self):
  self.store.add(1,now=1);recent=self.store.add(10,now=400)
  self.store.recover(420)
  self.assertEqual(self.store.claim(420)['id'],recent)
  self.assertIn('missed',[r['state'] for r in self.store.list()])
 def test_silence_only_current_ring_preserves_future_and_state_cannot_be_overwritten(self):
  key=self.store.add(1,now=100);future=self.store.add(50,now=100)
  self.store.claim(101)
  self.assertEqual(self.store.cancel(ringing_only=True),[key])
  self.store.finish(key,'completed')
  states={r['id']:r['state'] for r in self.store.list()}
  self.assertEqual(states[key],'silenced');self.assertEqual(states[future],'pending')
 def test_cancelled_timer_is_never_claimed(self):
  key=self.store.add(1,now=1);self.store.cancel(key)
  self.assertIsNone(self.store.claim(2))
 def test_limits_and_polish_duration_parser(self):
  for text,seconds in [('Ustaw timer na pięć minut',300),('Nastaw minutnik na 30 sekund',30),('Ustaw timer na jedną godzinę',3600),('ustaw timer na dwadzieścia pięć minut i 10 sekund',1510)]:
   result=parse(text)
   self.assertEqual(result[0],'create',text);self.assertEqual(result[1]['seconds'],seconds,text)
  for value in (True,0,-1,86401,1.5):
   with self.assertRaises(ValueError):self.store.add(value)
  for i in range(20):self.store.add(100)
  with self.assertRaises(ValueError):self.store.add(10)
 def test_no_arbitrary_commands_are_parsed_as_timer_actions(self):
  for text in ('wyłącz światła','co to jest timer','ustaw temperaturę na 20 stopni'):
   self.assertIsNone(parse(text))
  self.assertEqual(parse('ustaw timer na 5 minut i wyłącz światła')[0],'invalid')
 def test_panel_actions_validate_and_only_touch_scoped_database(self):
  (self.root/'timer_settings.json').write_text('{"enabled":true}')
  result=panel_action({'action':'test'},self.root)
  row=self.store.list()[0];self.assertEqual(row['ring_seconds'],3)
  self.assertEqual(panel_action({'action':'cancel','id':result['id']},self.root)['count'],1)
  with self.assertRaises(ValueError):panel_action({'action':'cancel','id':'../../'},self.root)
 def test_stop_is_scoped_to_ringing_only(self):
  runtime=Mock();runtime.cancel.return_value=1
  with patch('mini_timers._runtime',runtime):
   self.assertTrue(silence_for_stop('Stop. Stop.'))
   runtime.cancel.assert_called_once_with(ringing_only=True)
   self.assertFalse(silence_for_stop('Dziękuję'))
 def test_scheduler_fires_without_voice_request(self):
  player=Mock();played=threading.Event()
  def ring(cancel,seconds):played.set();cancel.wait(.1);return {'playing_confirmed':True}
  player.ring.side_effect=ring
  runtime=Runtime(self.root,player=player)
  try:
   key=runtime.store.add(1)
   self.assertTrue(played.wait(3))
   runtime.cancel(key)
  finally:runtime.close()
  self.assertNotEqual(runtime.store.list()[0]['state'],'ringing')

 def test_observed_timer_pronunciation_variants_are_scoped_to_duration_commands(self):
  for text in ('Ustaw tajemerna 10 sekund.','Ustaw tajemer na 10 sekund.','ustaw tajmer na dziesięć sekund','ustaw timerna 10 sekund'):
   self.assertEqual(parse(text),('create',{'seconds':10,'name':''}),text)
  self.assertIsNone(parse('co oznacza tajemer'))
  self.assertEqual(parse('ustaw tajemer na 10 sekund i wyłącz światła')[0],'invalid')
