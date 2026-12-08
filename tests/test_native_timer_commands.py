import json,sys,tempfile,time,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from mini_timers import Store,parse
from native_timer_probe import consume,submitted
class NativeVoiceTimerTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  (self.root/'timer_settings.json').write_text(json.dumps({'native_voice':True}))
  self.store=Store(self.root)
 def test_single_unit_duration(self):
  self.assertEqual(parse('ustaw timer na minutę'),('create',{'seconds':60,'name':''}))
  self.assertEqual(parse('ustaw timer na godzinę i pięć minut'),('create',{'seconds':3900,'name':''}))
 def test_create_and_named_cancel(self):
  message,key=consume('Ustaw timer na pięć minut o nazwie makaron',self.root)
  self.assertIn(b'timer.CREATE_TIMER',message)
  row=self.store.active()[0];self.assertEqual(row['backend'],'native');self.assertEqual(row['duration'],300)
  self.assertIsNone(self.store.claim(now=time.time()+301))
  self.assertEqual(self.store.active()[0]['state'],'ringing')
  result=consume('Wyłącz timer makaron',self.root);message,removed=result
  self.assertEqual(key,removed);self.assertIn(b'timer.REMOVE_TIMER',message)
  self.assertEqual(self.store.active()[0]['state'],'ringing')
  submitted(result,self.root)
  self.assertEqual(self.store.active()[0]['state'],'cancel_requested')
 def test_stop_preserves_future_timers(self):
  consume('ustaw timer na pięć minut',self.root)
  key=self.store.add(1,backend='native',now=time.time()-5)
  message,removed=consume('STOP',self.root)
  self.assertEqual(key,removed);self.assertIn(b'timer.REMOVE_TIMER',message)
  self.assertEqual(len(self.store.active()),2)  # Preparation has no side effects.

 def test_ringing_timer_wins_over_future_timer(self):
  ringing=self.store.add(1,backend='native',now=time.time()-5)
  future=self.store.add(300,backend='native')
  result=consume('wyłącz timer',self.root)
  self.assertEqual(result[1],ringing);self.assertNotIn(future.encode(),result[0])
  submitted(result,self.root)
  rows={r['id']:r for r in self.store.active()}
  self.assertEqual(rows[ringing]['state'],'cancel_requested')
  self.assertEqual(rows[future]['state'],'pending')
  self.assertEqual(consume('STOP',self.root)[1],ringing)  # Retry the due timer, preserve the future one.

 def test_prepared_command_failure_preserves_retry(self):
  key=self.store.add(10,backend='native')
  consume('wyłącz timer',self.root)  # Simulate TTS/output failure before submission.
  self.assertEqual(self.store.active()[0]['state'],'pending')
  self.assertEqual(consume('wyłącz timer',self.root)[1],key)

 def test_old_removal_request_does_not_block_new_timer(self):
  old=self.store.add(1,backend='native',now=time.time()-5)
  submitted(consume('wyłącz timer',self.root),self.root)
  new=self.store.add(300,backend='native')
  self.assertEqual(consume('wyłącz timer',self.root)[1],new)
  self.assertEqual(consume('STOP',self.root)[1],old)  # Only due timer: explicit retry.

 def test_cast_fallback_cannot_silently_remove_native_timer(self):
  key=self.store.add(1,backend='native',now=time.time()-5)
  self.assertFalse(self.store.cancel(key));self.assertFalse(self.store.cancel(ringing_only=True))
  self.assertEqual(self.store.active()[0]['id'],key)

 def test_disabled_native_handler_does_not_remove_timer(self):
  self.store.add(10,backend='native')
  (self.root/'timer_settings.json').write_text(json.dumps({'native_voice':True,'enabled':False}))
  self.assertIsNone(consume('wyłącz timer',self.root))

 def test_named_cast_timer_is_not_blocked_by_unrelated_native_timer(self):
  from mini_timers import Runtime
  native=self.store.add(300,'herbata',backend='native')
  cast=self.store.add(300,'makaron',backend='cast')
  runtime=Runtime.__new__(Runtime);runtime.root=self.root;runtime.store=self.store
  runtime.cancel=lambda key=None,ringing_only=False:self.store.cancel(key,ringing_only)
  self.assertEqual(runtime.handle(parse('wyłącz timer makaron')),'Timer anulowany.')
  self.assertEqual([r['id'] for r in self.store.active()],[native])
  submitted(consume('wyłącz timer herbata',self.root),self.root)
  newer=self.store.add(300,backend='cast')
  self.assertIsNone(consume('wyłącz timer',self.root))  # Cast belongs to the scheduler.
  self.assertEqual(runtime.handle(parse('wyłącz timer')),'Timer anulowany.')
  self.assertNotIn(newer,[r['id'] for r in self.store.active()])
 def test_ambiguous_cancel_does_not_remove_anything(self):
  consume('ustaw timer na minutę',self.root);consume('ustaw timer na dwie minuty',self.root)
  self.assertIsNone(consume('wyłącz timer',self.root));self.assertEqual(len(self.store.active()),2)
  result=consume('anuluj wszystkie timery',self.root)
  self.assertIn(b'timer.REMOVE_TIMER',result[0]);submitted(result,self.root)
  self.assertTrue(all(r['state']=='cancel_requested' for r in self.store.active()))
 def test_native_timers_survive_server_recovery_without_cast_replay(self):
  key=self.store.add(60,backend='native',now=time.time()-70)
  self.store.recover();self.assertIsNone(self.store.claim())
  self.assertEqual(self.store.active()[0]['id'],key)
 def test_cast_and_native_are_separate(self):
  native=self.store.add(1,backend='native',now=time.time()-5)
  cast=self.store.add(1,backend='cast',now=time.time()-5)
  self.assertEqual(self.store.claim()['id'],cast)
  self.assertNotEqual(native,cast)
 def test_invalid_and_non_timer_phrases_do_not_create(self):
  for phrase in ['ustaw timer na zero minut','ustaw alarm na siódmą','stop muzyka','ile zostało na timerze']:
   self.assertIsNone(consume(phrase,self.root))
  self.assertFalse(self.store.active())
if __name__=='__main__':unittest.main()
