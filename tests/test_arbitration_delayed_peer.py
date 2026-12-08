"""Recorded arrival timing regression; quality values remain synthetic test data."""
import unittest
import test_speaker_arbitration as base
from speaker_arbitration import Probe
import numpy as np

class DelayedArbitrationTests(unittest.TestCase):
    setUp=base.ArbitrationTests.setUp
    row=base.ArbitrationTests.row
    decisions=base.ArbitrationTests.decisions

    def candidates(self):
        fast=self.row('fast')
        fast['metrics'].update(capture_finished=False,ready=False,ready_mono=None,eligible_mono=101.36864,
            first_voice_ms=1368.64,voice_ms=144,snr_db=15.62,block_snrs=[16.66])
        delayed=self.row('delayed',100.20779)
        delayed['metrics'].update(capture_finished=False,ready=False,ready_mono=None,eligible_mono=None,
            voiced=False,first_voice_ms=None,voice_ms=0,snr_db=None,block_snrs=[])
        return fast,delayed

    def test_registered_device_without_vad_yet_is_not_a_measured_loser(self):
        self.store.update(self.candidates(),now=101.57024)
        self.assertEqual(self.decisions(),[])

    def test_later_better_sample_can_win_before_capture_finishes(self):
        fast,delayed=self.candidates();self.store.update([fast,delayed],now=101.57024)
        delayed['metrics'].update(voiced=True,first_voice_ms=1469.52,voice_ms=36,snr_db=31.76)
        self.store.update([delayed],now=101.70);self.assertEqual(self.decisions(),[])
        delayed['metrics'].update(voice_ms=216,ready=True,ready_mono=101.86,eligible_mono=101.78,block_snrs=[30.97,32.88])
        fast['metrics'].update(voice_ms=400,ready=True,ready_mono=101.8)
        self.store.update([fast,delayed],now=101.86)
        decision=self.decisions()[0]
        self.assertEqual(decision['winner'],'delayed')
        self.assertGreater(decision['comparison_wait_ms'],0)
        self.assertLess(decision['decision_ms'],2000)

    def test_later_worse_sample_does_not_get_a_room_priority(self):
        fast,delayed=self.candidates();self.store.update([fast,delayed],now=101.57024)
        delayed['metrics'].update(voiced=True,first_voice_ms=1469.52,voice_ms=216,snr_db=7,
            ready=True,ready_mono=101.86,eligible_mono=101.78)
        self.store.update([delayed],now=101.86)
        self.assertEqual(self.decisions()[0]['winner'],'fast')

    def test_silent_peer_has_a_bounded_comparison_budget(self):
        self.store.update(self.candidates(),now=101.57024)
        self.store.update([],now=101.93)
        self.assertEqual(self.decisions()[0]['winner'],'fast')

    def test_single_candidate_does_not_wait_for_an_absent_competitor(self):
        fast,_=self.candidates();self.store.update([fast],now=101.57024)
        self.assertEqual(self.decisions()[0]['winner'],'fast')
        self.assertEqual(self.decisions()[0]['comparison_wait_ms'],0)

    def test_waiting_cohort_does_not_stall_a_separate_question(self):
        fast,delayed=self.candidates();other=self.row('separate',101.1)
        self.store.update([fast,delayed,other],now=101.57024)
        self.assertEqual([d['winner'] for d in self.decisions()],['separate'])

    def test_capture_keeps_final_quality_without_speech_audio(self):
        sink=base.Sink();probe=Probe(sink,'generic',clock=lambda:100.)
        probe.feed(np.full(3200,.1,dtype='float32'),True)
        probe.finish(diagnostics={'reason':'speech followed by silence'})
        capture=next(row['metadata'] for row in sink.rows if row.get('kind')=='capture')
        self.assertEqual(capture['final_observation']['observer_version'],12)
        self.assertEqual(capture['final_observation']['voice_ms'],200)
        self.assertTrue(capture['final_observation']['capture_finished'])
        self.assertNotIn('pcm',capture);self.assertNotIn('text',capture)
