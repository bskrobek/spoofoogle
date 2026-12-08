import json,tempfile,time,unittest,queue
from pathlib import Path
from unittest.mock import Mock,patch
from types import SimpleNamespace
import numpy as np
import test_speaker_arbitration as base
import test_panel as panel_tests
from arbitration_gate import decide,similar,signature,save_mode
from speaker_arbitration import Store,Probe

class GateTests(unittest.TestCase):
 def setUp(self):
  base.ArbitrationTests.setUp(self)
  (self.app/'speaker_arbitration.json').write_text('{"mode":"active"}')
 def row(self,*args,**kwargs):
  row=base.ArbitrationTests.row(self,*args,**kwargs);row['metrics']['observer_version']=8;return row
 def elected(self):
  one=self.row('one');one['metrics']['snr_db']=30
  two=self.row('two');two['metrics']['snr_db']=10
  self.store.update([one,two],now=100.3)
 def test_winner_is_allowed_and_loser_is_suppressed(self):
  self.elected()
  self.assertEqual(decide(self.app,'one','one',100)['action'],'allow')
  result=decide(self.app,'two','two',100)
  self.assertEqual(result['action'],'suppress');self.assertEqual(result['winner'],'one')
 def test_low_confidence_comparison_has_one_owner_but_missing_decision_fails_open(self):
  self.store.update([self.row('one'),self.row('two')],now=100.3)
  self.assertEqual(decide(self.app,'one','one',100)['action'],'allow')
  self.assertEqual(decide(self.app,'two','two',100)['action'],'suppress')
  self.assertEqual(decide(self.app,'missing','two',100)['action'],'allow')
 def test_mode_switch_is_hot_and_preserves_echo_setting(self):
  self.elected()
  path=self.app/'speaker_arbitration.json';path.write_text('{"mode":"active","echo_guard":true}')
  save_mode(self.app,'shadow','active')
  self.assertTrue(json.loads(path.read_text())['echo_guard'])
  self.assertEqual(decide(self.app,'two','two',100)['action'],'allow')
  with self.assertRaises(ValueError):save_mode(self.app,'off','active')
 def test_old_algorithm_is_not_used_for_active_suppression(self):
  a=self.row('one');a['metrics'].update(observer_version=6,snr_db=30)
  self.store.update([a,self.row('two')],now=100.3)
  self.assertEqual(decide(self.app,'two','two',100)['action'],'allow')
 def test_late_same_utterance_signature_uses_earlier_winner(self):
  a=self.row('first');self.store.update([a],now=100.3)
  late=self.row('late',101.2);self.store.update([late],now=101.5)
  value={'origin':100.8,'values':np.random.default_rng(42).integers(-30,30,70).tolist()}
  self.store.update([{'kind':'signature','token':'first','created':time.time(),'signature':value}],now=101.51)
  result=decide(self.app,'late','late',101.2,dict(value,origin=100.9))
  self.assertEqual(result['action'],'suppress');self.assertEqual(result['winner'],'first')
  self.assertEqual(result['reason'],'late_matching_utterance')
 def test_time_proximity_alone_does_not_suppress_independent_conversation(self):
  self.store.update([self.row('first')],now=100.3)
  self.store.update([self.row('late',101.2)],now=101.5)
  value={'origin':100.8,'values':np.random.default_rng(42).integers(-30,30,70).tolist()}
  other={'origin':100.8,'values':np.random.default_rng(44).integers(-30,30,70).tolist()}
  self.store.update([{'kind':'signature','token':'first','created':time.time(),'signature':value}],now=101.51)
  self.assertEqual(decide(self.app,'late','late',101.2,other)['action'],'allow')
  self.assertEqual(decide(self.app,'late','late',101.2)['action'],'allow')
 def test_missing_database_does_not_block_question(self):
  self.assertEqual(decide(self.app,'two','two',100)['action'],'allow')
 def test_energy_signature_is_gain_invariant_and_rejects_flat_noise(self):
  envelope=np.random.default_rng(4).uniform(.01,.3,70)
  pcm=np.repeat(envelope,320).astype('float32')
  activity=SimpleNamespace(first_speech_start=0,samples=len(pcm),last_speech_end=len(pcm),chunks=[pcm])
  first=signature(activity,102)
  activity.chunks=[pcm*.1];second=signature(activity,102.1)
  self.assertTrue(similar(first,second))
  activity.chunks=[np.ones(len(pcm),dtype='float32')*.1]
  self.assertIsNone(signature(activity,102))

 def test_microphone_signature_difference_does_not_override_same_group_selection(self):
  self.elected()
  value={'origin':100.8,'values':np.random.default_rng(42).integers(-30,30,70).tolist()}
  other={'origin':100.8,'values':np.random.default_rng(44).integers(-30,30,70).tolist()}
  self.store.update([{'kind':'signature','token':'one','created':time.time(),'signature':value}],now=101)
  self.assertEqual(decide(self.app,'two','two',100,other)['action'],'suppress')
  self.assertEqual(decide(self.app,'two','two',100,value)['action'],'suppress')

class ProtocolGateTests(unittest.TestCase):
 def server(self,verdict):
  from s3_offline import OfflineS3,Turn
  from cast_offline_reference_sender import canonical_frame
  callback=Mock(side_effect=lambda request,out,stream,seq:out.sendall(canonical_frame(1,stream,flags=5)))
  probe=Mock();probe.permit.return_value=verdict
  server=OfflineS3(b'',callback,clock=lambda:20,start_worker=lambda f:f())
  server.turns[1]=Turn(last_audio=19,started=18,captured=bytearray(b'abc'),arbitration_probe=probe)
  return server,callback,probe
 def test_loser_sends_done_and_success_without_calling_engine(self):
  server,callback,probe=self.server({'action':'suppress','winner':'primary','reason':'selected_other_speaker'})
  server.finish(1,'speech followed by silence')
  callback.assert_not_called();probe.record_suppression.assert_called_once()
  output=[]
  while not server.output.empty():output.append(server.output.get_nowait())
  self.assertIn((1,'conversation_end',None),output)
  self.assertIn((1,'data',b'\x00\x00\x00\x00\x02\x08\x01'),output)
  trailers=[v for stream,kind,v in output if kind=='trailers']
  self.assertEqual(trailers,[[('grpc-status','0')]])
 def test_winner_and_coordinator_failure_call_engine_once(self):
  server,callback,probe=self.server({'action':'allow','reason':'selected_speaker'})
  server.finish(1,'speech followed by silence');callback.assert_called_once()

 def test_capture_time_is_preserved_before_agent_queueing(self):
  server,callback,probe=self.server({'action':'allow','reason':'selected_speaker'})
  with patch('s3_offline.time.time',return_value=100):server.finish(1,'speech followed by silence')
  self.assertEqual(callback.call_args.args[1].capture_ended_at,99)
  server,callback,probe=self.server({});probe.permit.side_effect=RuntimeError('database unavailable')
  server.finish(1,'speech followed by silence');callback.assert_called_once()

 def test_controlled_onboarding_test_can_bypass_arbitration(self):
  import threading
  from s3_offline import run_offline_s3
  stop=threading.Event();stop.set()
  with patch('speaker_arbitration.factory') as factory:
   run_offline_s3(Mock(),Mock(),b'',stop_event=stop,arbitration_enabled=False)
  factory.assert_not_called()

 def test_existing_connection_can_reenable_selection_for_new_turns(self):
  import threading
  from s3_offline import run_offline_s3
  stop=threading.Event();stop.set();probe=object()
  server=Mock(dead=False,debug_connection=1,turns={})
  with patch('speaker_arbitration.factory',side_effect=[None,lambda:probe]),patch('s3_offline.OfflineS3',return_value=server) as build:
   run_offline_s3(Mock(),Mock(),b'',stop_event=stop)
   self.assertIs(build.call_args.kwargs['arbitration_factory'](),probe)

class GateAPITests(unittest.TestCase):
 setUp=panel_tests.PanelTests.setUp
 stop=panel_tests.PanelTests.stop
 request=panel_tests.PanelTests.request
 login=panel_tests.PanelTests.login
 def test_mode_change_requires_auth_and_strict_payload(self):
  body={'mode':'active','expected_mode':'shadow'}
  self.assertEqual(self.request('POST','/api/arbitration',body,{'X-Mini-Panel':'1'})[0],401)
  headers=self.login()
  self.assertEqual(self.request('POST','/api/arbitration',{**body,'extra':True},headers)[0],400)
  with patch('arbitration_gate.save_mode',return_value={'mode':'active'}) as save:
   self.assertEqual(self.request('POST','/api/arbitration',body,headers)[0],200)
   save.assert_called_once_with(self.root,'active','shadow')
