"""Synthetic capture timing across transport, IPC, and dashboard data."""
import json,queue,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from panel_data import turns
from s3_offline import OfflineS3,Turn
from device_agent_bridge import Agent

class CaptureMetricTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  self.started=time.time()
 def write(self,root,capture=None,include=True):
  logs=root.parent/'logs';logs.mkdir(exist_ok=True,parents=True)
  row={'started':self.started,'recorded_utc_seconds':self.started+2,'stream':3,'elapsed_seconds':2,'delivery':'submitted','times_seconds':{'whisper':1}}
  if include:row['capture_seconds']=capture
  (logs/'native_turns.jsonl').write_text(json.dumps(row)+'\n')
 def test_metric_survives_absent_transport_log(self):
  self.write(self.root,4.2)
  r=turns(self.root)[0]
  self.assertEqual((r['capture'],r['total'],r['capture_source']),(4.2,6.2,'metric'))
 def test_missing_and_invalid_values_are_unknown_not_zero(self):
  for value in (None,True,-1,float('nan'),float('inf'),'4'):
   self.write(self.root,value);r=turns(self.root)[0]
   self.assertIsNone(r['capture']);self.assertIsNone(r['total'])
 def test_zero_is_a_valid_measurement(self):
  self.write(self.root,0);r=turns(self.root)[0]
  self.assertEqual(r['capture'],0);self.assertEqual(r['total'],2)
 def test_ambiguous_legacy_stream_does_not_guess(self):
  self.write(self.root,include=False)
  with patch('panel_data.capture_times',return_value=[(self.started,3,4),(self.started+.5,3,7)]):
   self.assertIsNone(turns(self.root)[0]['capture'])
 def test_same_stream_on_two_devices_keeps_own_measurement(self):
  other=self.root.parent/'runtime/device_agents/0123456789abcdef/app';other.mkdir(parents=True)
  self.write(self.root,3.2);self.write(other,6.5)
  data=turns(self.root)
  self.assertEqual({r['speaker_id']:r['capture'] for r in data},{'primary':3.2,'0123456789abcdef':6.5})
 def test_capture_is_frozen_before_delayed_worker(self):
  now=[13.25];callbacks=[];outputs=[]
  server=OfflineS3(b'',lambda request,output,*args:outputs.append(output),clock=lambda:now[0],start_worker=callbacks.append)
  server.turns[3]=Turn(started=10,last_audio=12,captured=bytearray(b'x'))
  server.finish(3,'synthetic');now[0]=20;callbacks[0]()
  self.assertEqual(outputs[0].capture_seconds,3.25)
 def test_bridge_passes_capture_for_continuation(self):
  agent=Agent.__new__(Agent);agent.serial=0;agent.closed=False;agent.lock=threading.Lock();agent.messages=queue.Queue();agent._send=Mock()
  agent.messages.put({'type':'complete','request_id':1})
  class Output: capture_seconds=5.75;arbitration_context=None
  agent.callback(b'request',Output(),3,0,continuation=True)
  self.assertEqual(agent._send.call_args.args[0]['capture_seconds'],5.75)
  self.assertTrue(agent._send.call_args.args[0]['continuation'])

if __name__=='__main__':unittest.main()
