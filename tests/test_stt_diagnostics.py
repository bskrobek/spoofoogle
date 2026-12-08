import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
import numpy as np
import stt_diagnostics as diag
class STTDiagnosticsTests(unittest.TestCase):
 def test_counts_do_not_include_raw_packets_or_fingerprints(self):
  a=b'x'*64;b=b'y'*64
  self.assertEqual(diag.packet_counts([a,a,b,a]),{'packet_count':4,'compared_packet_count':4,'identical_packet_extras':2,'adjacent_identical_packets':1})
 def test_silence_is_not_evidence_of_duplicate_voice(self):
  self.assertEqual(diag.pcm_counts(np.zeros(16000,dtype='float32'))['identical_nonquiet_pcm_extras'],0)
  repeated=np.ones(3200,dtype='float32')*.1
  self.assertEqual(diag.pcm_counts(np.tile(repeated,2))['identical_nonquiet_pcm_extras'],1)
 def test_segment_summary_never_retains_text(self):
  self.assertEqual(diag.segment_summary([SimpleNamespace(text='private',start=0.,end=1.25,avg_logprob=-.5)]),[{'start':0.,'end':1.25,'avg_logprob':-.5}])
 def test_disabled_diagnostics_never_schedule_model(self):
  engine=Mock()
  with patch.object(diag,'active',return_value=False),patch.object(diag.threading,'Timer') as timer:
   diag.schedule_stop_comparison(engine,None,np.zeros(16000),[{'start':0,'end':8000}],'Stop',[],1,0)
  timer.assert_not_called()
