import sys,unittest,tempfile,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from native_timer_probe import arm,consume,build_probe
from audit_wire import fields

class NativeTimerProbeTests(unittest.TestCase):
 def test_wire_payload_matches_recovered_required_fields(self):
  message,key=build_probe(timer_id='a'*32)
  self.assertEqual(key,'a'*32)
  found=[]
  def visit(raw,depth=0):
   if depth>14:return
   try:items=list(fields(raw))
   except ValueError:return
   if (1,2,b'assistant.api.params.TimerParams') in items:
    found.extend(v for n,w,v in items if n==2 and w==2)
   for n,w,v in items:
    if w==2:visit(v,depth+1)
  visit(message[5:])
  self.assertEqual(len(found),1)
  outer=list(fields(found[0]));self.assertEqual(len(outer),1)
  self.assertEqual(outer[0][:2],(1,2))
  timer=list(fields(outer[0][2]))
  self.assertIn((1,2,b'a'*32),timer)
  self.assertIn((3,0,30000),timer)
  self.assertIn((4,0,30000),timer)
  self.assertNotIn(b'tts.OUTPUT',message)
 def test_unarmed_has_no_effect(self):
  with tempfile.TemporaryDirectory() as d:self.assertIsNone(consume('test natywnego timera',Path(d)/'app'))
 def test_exact_phrase_and_one_shot(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir();arm(root)
   self.assertIsNone(consume('ustaw timer na 5 minut',root))
   self.assertIsNotNone(consume('Test natywnego timera.',root))
   self.assertIsNone(consume('test natywnego timera',root))
 def test_cancel_only_targets_claimed_probe(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir()
   self.assertIsNone(consume('anuluj test natywnego timera',root))
   arm(root);_,key=consume('test natywnego timera',root)
   message,removed_key=consume('anuluj test natywnego timera',root)
   self.assertEqual(key,removed_key)
   self.assertIn(b'timer.REMOVE_TIMER',message)
   self.assertIsNone(consume('anuluj test natywnego timera',root))
 def test_real_transcript_and_short_cancel(self):
  for phrase in ['Anuluj, test, natywnego, timera.','anuluj test','Anuluj test natywnego Taimera.']:
   with tempfile.TemporaryDirectory() as d:
    root=Path(d)/'app';root.mkdir();arm(root);consume('test natywnego timera',root)
    self.assertIsNotNone(consume(phrase,root))
 def test_stop_only_claims_active_test_and_preserves_normal_commands(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir()
   self.assertIsNone(consume('STOP',root))
   arm(root);consume('test natywnego timera',root)
   self.assertIsNone(consume('stop muzyka',root))
   message,_=consume('Stop. Stop.',root)
   self.assertIn(b'timer.REMOVE_TIMER',message)
   self.assertIsNone(consume('stop',root))
 def test_expired_arm_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'app';root.mkdir();arm(root)
   path=root.parent/'runtime/native_timer_probe.json'
   cfg=json.loads(path.read_text());cfg['expires']=time.time()-1;path.write_text(json.dumps(cfg))
   self.assertIsNone(consume('test natywnego timera',root))
 def test_unbounded_duration_rejected(self):
  for v in [True,0,4,61,999999,'30']:
   with self.assertRaises(ValueError):build_probe(seconds=v)
if __name__=='__main__':unittest.main()
