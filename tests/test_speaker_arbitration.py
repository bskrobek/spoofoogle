import json,sqlite3,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from speaker_arbitration import Store,Probe,snapshot,factory,db_path

class Sink:
 def __init__(self):self.rows=[]
 def submit(self,row):self.rows.append(row)

class ArbitrationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.app=Path(self.tmp.name)/'app';self.app.mkdir()
  (self.app/'linux_network.json').write_text('{}')
  (self.app/'speaker_arbitration.json').write_text('{"mode":"shadow"}')
  self.store=Store(db_path(self.app))
 def row(self,speaker,start=100,level=-25,voiced=True,token=None):
  return {'token':token or speaker,'speaker_id':speaker,'started':start,'created':time.time(),
   'metrics':{'observer_version':8,'capture_finished':True,'level_db':level,'snr_db':level+60,'clipping':0,'audio_ms':200,'voice_ms':200 if voiced else 0,'continuity':1,'voiced':voiced,'ready':True,'ready_mono':start+.2,'first_voice_ms':0 if voiced else None}}
 def decisions(self):return snapshot(self.app)['decisions']
 def test_racing_devices_choose_one_proposal_without_waiting_for_complete_audio(self):
  self.store.update([self.row('gen1'),self.row('gen2',100.05,-15)],now=100.1)
  self.assertEqual(self.decisions(),[])
  self.store.update([],now=100.301)
  d=self.decisions()[0];self.assertEqual(d['winner'],'gen2');self.assertEqual(len(d['candidates']),2)
  self.assertAlmostEqual(d['decision_ms'],301)
 def test_loud_noise_cannot_beat_confirmed_voice(self):
  self.store.update([self.row('noise',level=-1,voiced=False),self.row('voice',level=-40)],now=100.301)
  self.assertEqual(self.decisions()[0]['winner'],'voice')
 def test_separate_late_requests_are_not_collapsed(self):
  self.store.update([self.row('one'),self.row('two',101)],now=102)
  self.assertEqual(len(self.decisions()),2)
 def test_two_wakes_from_one_device_are_not_one_cohort(self):
  self.store.update([self.row('same',token='first'),self.row('same',100.1,token='second')],now=101)
  self.assertEqual(len(self.decisions()),2)
 def test_late_metric_updates_do_not_re_elect_or_change_final_decision(self):
  row=self.row('one');self.store.update([row],now=101)
  row['metrics']['level_db']=-1;self.store.update([row],now=102)
  self.assertEqual(len(self.decisions()),1)
  self.assertEqual(self.decisions()[0]['candidates'][0]['level_db'],-25)
 def test_silence_has_no_winner_and_snapshot_is_scoped(self):
  self.store.update([self.row('one',voiced=False)],now=101)
  self.assertIsNone(self.decisions()[0]['winner'])
  self.assertEqual(snapshot(self.app,{'other'})['decisions'],[])
 def test_probe_is_bounded_and_never_opens_database_or_stores_audio(self):
  now=[100.];sink=Sink();probe=Probe(sink,'device',clock=lambda:now[0])
  with patch('sqlite3.connect',side_effect=AssertionError('audio path must not use sqlite')):
   for _ in range(20):probe.feed(np.ones(1600,dtype='float32')*.1,True)
   now[0]=100.1;probe.feed(np.ones(1600,dtype='float32'),True)
   now[0]=100.4;probe.feed(np.ones(1600,dtype='float32'),True)
  self.assertLessEqual(probe.samples,9600)
  self.assertTrue(sink.rows)
  self.assertNotIn('pcm',json.dumps(sink.rows))
  self.assertTrue(all(not isinstance(v,np.ndarray) for r in sink.rows for v in r.values()))
 def test_shared_location_follows_canonical_network_config_and_missing_config_is_off(self):
  (self.app/'speaker_arbitration.json').unlink();self.assertIsNone(factory(self.app))
  worker=self.app.parent/'runtime/device_agents/1234567890abcdef/app';worker.mkdir(parents=True)
  (worker/'linux_network.json').symlink_to(self.app/'linux_network.json')
  self.assertEqual(db_path(worker),db_path(self.app))
 def test_retention_and_history_stay_bounded(self):
  self.store.update([self.row('one',100+i,token=str(i)) for i in range(120)],now=1000)
  self.assertLessEqual(len(self.decisions()),30)
  with sqlite3.connect(db_path(self.app)) as db:
   self.assertLessEqual(db.execute('SELECT COUNT(*) FROM decisions').fetchone()[0],100)
  old=self.row('old',2000);old['created']=time.time()-700
  self.store.update([old],now=2001)
  self.assertFalse(any(c['speaker_id']=='old' for d in self.decisions() for c in d['candidates']))
 def test_corrupt_database_does_not_break_panel(self):
  db_path(self.app).parent.mkdir(parents=True);db_path(self.app).write_bytes(b'broken')
  self.assertIn('error',snapshot(self.app))

 def test_observer_failure_cannot_stop_audio_or_existing_vad(self):
  from types import SimpleNamespace
  from unittest.mock import Mock
  from s3_offline import OfflineS3,Turn
  frame=SimpleNamespace(layout=SimpleNamespace(channels=[1]),sample_rate=16000)
  mono=Mock();mono.to_ndarray.return_value=np.ones(1600,dtype='float32')*.1
  decoder=Mock();decoder.parse.return_value=[object()];decoder.decode.return_value=[frame]
  activity=Mock();activity.feed.return_value=0.;activity.voiced=True
  bad_probe=Mock();bad_probe.feed.side_effect=RuntimeError('observer unavailable')
  server=OfflineS3(b'',lambda *args:None,arbitration_factory=lambda:bad_probe)
  server.av=SimpleNamespace(FFmpegError=type('SyntheticDecodeError',(Exception,),{}))
  turn=Turn(saw_wake=True,last_audio=1,decoder=decoder,activity=activity,resampler=Mock())
  turn.resampler.resample.return_value=[mono]
  server._audio(turn,b'payload')
  self.assertTrue(turn.voiced);self.assertIsNone(turn.arbitration_probe)
  activity.feed.assert_called_once()
 def test_continuation_does_not_enter_a_new_election(self):
  from types import SimpleNamespace
  from unittest.mock import Mock
  from s3_offline import OfflineS3,Turn
  frame=SimpleNamespace(layout=SimpleNamespace(channels=[1]),sample_rate=16000)
  mono=Mock();mono.to_ndarray.return_value=np.ones(1600,dtype='float32')
  decoder=Mock();decoder.parse.return_value=[object()];decoder.decode.return_value=[frame]
  activity=Mock();activity.feed.return_value=0.;activity.voiced=True
  factory_mock=Mock()
  server=OfflineS3(b'',lambda *args:None,arbitration_factory=factory_mock)
  server.av=SimpleNamespace(FFmpegError=type('SyntheticDecodeError',(Exception,),{}))
  turn=Turn(saw_wake=False,followup=True,last_audio=1,decoder=decoder,activity=activity,resampler=Mock())
  turn.resampler.resample.return_value=[mono]
  server._audio(turn,b'payload');factory_mock.assert_not_called();self.assertTrue(turn.voiced)

 def test_root_transport_explicitly_identifies_managed_speakers(self):
  from unittest.mock import Mock
  for key in ('5555666677778888','9999aaaabbbbcccc','primary'):
   with patch('speaker_arbitration.Reporter',return_value=Mock()):
    self.assertEqual(factory(self.app,speaker_id=key)().speaker,key)
 def test_transport_passes_speaker_identity_to_observer(self):
  import threading
  from unittest.mock import Mock
  from s3_offline import run_offline_s3
  event=threading.Event();event.set()
  with patch('speaker_arbitration.factory',return_value=None) as make:
   run_offline_s3(Mock(),lambda *args:None,b'',stop_event=event,arbitration_speaker='9999aaaabbbbcccc')
  self.assertEqual(make.call_args.kwargs['speaker_id'],'9999aaaabbbbcccc')
 def test_late_voice_can_supply_the_first_decision_without_waiting_after_capture(self):
  clock=[100.];sink=Sink();probe=Probe(sink,'office',clock=lambda:clock[0])
  for i in range(10):
   clock[0]=100+i*.08;probe.feed(np.ones(1600,dtype='float32')*.01,False)
  self.store.update(sink.rows,now=100.8);sink.rows.clear()
  self.assertEqual(self.decisions(),[])
  clock[0]=100.9;probe.feed(np.ones(1600,dtype='float32')*.1,True)
  clock[0]=101.;probe.feed(np.ones(1600,dtype='float32')*.1,True)
  self.store.update(sink.rows,now=101.01)
  d=self.decisions()[0]
  self.assertEqual(d['winner'],'office');self.assertEqual(d['decision_ms'],1010)
  self.assertAlmostEqual(d['candidates'][0]['first_voice_ms'],900)
  self.assertAlmostEqual(d['after_voice_ms'],110)
  self.assertTrue(d['identity_verified'])
 def test_old_incorrect_identity_metrics_are_explicitly_marked(self):
  row=self.row('primary');row['metrics']['observer_version']=1
  self.store.update([row],now=101)
  self.assertFalse(self.decisions()[0]['identity_verified'])

 def test_weaker_absolute_signal_with_better_snr_can_win(self):
  bathroom=self.row('bathroom',level=-40);bathroom['metrics']['snr_db']=20
  distant=self.row('distant',level=-10);distant['metrics']['snr_db']=6
  self.store.update([bathroom,distant],now=100.3)
  self.assertEqual(self.decisions()[0]['winner'],'bathroom')
 def test_equal_quality_has_one_explicit_low_confidence_owner(self):
  self.store.update([self.row('bathroom'),self.row('office')],now=100.3)
  self.assertEqual(self.decisions()[0]['winner'],'bathroom');self.assertEqual(self.decisions()[0]['reason'],'best_available_speech')
  self.assertTrue(self.decisions()[0]['candidates'][0]['low_confidence_selection'])
 def test_normalization_is_invariant_to_constant_microphone_gain(self):
  snrs=[];levels=[]
  for gain in (1.,.1):
   clock=[100.];sink=Sink();probe=Probe(sink,'generic',clock=lambda:clock[0])
   for i in range(10):
    clock[0]=100+i*.08;probe.feed(np.ones(1600,dtype='float32')*.01*gain,False)
   clock[0]=100.9;probe.feed(np.ones(1600,dtype='float32')*.1*gain,True)
   clock[0]=101.;probe.feed(np.ones(1600,dtype='float32')*.1*gain,True)
   metrics=[r['metrics'] for r in sink.rows if 'metrics' in r][-1]
   snrs.append(metrics['snr_db']);levels.append(metrics['level_db'])
  self.assertAlmostEqual(snrs[0],snrs[1],places=1)
  self.assertAlmostEqual(levels[0]-levels[1],20,places=1)
 def test_no_background_does_not_invent_snr(self):
  sink=Sink();probe=Probe(sink,'generic',clock=lambda:100)
  probe.feed(np.ones(3200,dtype='float32')*.1,True)
  self.store.update(sink.rows,now=100.3)
  self.assertEqual(self.decisions(),[])
  sink.rows.clear();probe.finish()
  self.store.update(sink.rows,now=100.4)
  self.assertIsNone(self.decisions()[0]['winner'])
  self.assertIsNone(self.decisions()[0]['candidates'][0]['snr_db'])
 def test_silence_timeout_and_short_utterances_are_bounded(self):
  clock=[100.];sink=Sink();probe=Probe(sink,'generic',clock=lambda:clock[0])
  probe.feed(np.ones(1600,dtype='float32')*.01,False)
  self.store.update(sink.rows,now=100.3);self.assertEqual(self.decisions(),[])
  self.store.update([],now=103.01);self.assertEqual(self.decisions()[0]['reason'],'no_usable_speech')
  probe.finish();self.assertTrue(probe.ready)
 def test_grace_does_not_wait_for_full_recording(self):
  a=self.row('one');b=self.row('two',100.05)
  a['metrics']['ready_mono']=101.;b['metrics'].update(ready=False,voice_ms=0,voiced=False,first_voice_ms=None)
  self.store.update([a,b],now=101.05);self.assertEqual(self.decisions(),[])
  self.store.update([],now=101.13);self.assertEqual(self.decisions()[0]['winner'],'one')
 def test_pending_cohort_does_not_stall_unrelated_later_question(self):
  a=self.row('pending');a['metrics'].update(ready=False,voice_ms=0,voiced=False)
  b=self.row('later',101)
  self.store.update([a,b],now=101.3)
  self.assertEqual(self.decisions()[0]['winner'],'later')

 def test_office2_real_partial_sample_is_not_excluded(self):
  office1=self.row('office1',level=-24.66);office1['metrics']['snr_db']=15.71
  office2=self.row('office2',100.05,level=-9.36)
  office2['metrics'].update(ready=False,ready_mono=None,voice_ms=144,audio_ms=144,snr_db=24.18,clipping=.0161)
  self.store.update([office1,office2],now=100.3)
  d=self.decisions()[0];self.assertEqual(d['winner'],'office2')
  selected=next(c for c in d['candidates'] if c['speaker_id']=='office2')
  self.assertEqual(selected['sample_confidence'],.72)
 def test_short_high_snr_burst_is_not_a_valid_candidate(self):
  a=self.row('real');b=self.row('burst');b['metrics'].update(voice_ms=36,snr_db=40)
  self.store.update([a,b],now=100.3);self.assertEqual(self.decisions()[0]['winner'],'real')
 def test_small_partial_advantage_selects_one_low_confidence_owner(self):
  a=self.row('full');a['metrics']['snr_db']=20
  b=self.row('partial');b['metrics'].update(ready=False,voice_ms=108,snr_db=24)
  self.store.update([a,b],now=100.3);self.assertEqual(self.decisions()[0]['winner'],'partial')
 def test_bedroom_359ms_later_joins_pending_group_without_fixed_wait(self):
  first=self.row('bathroom');first['metrics']['snr_db']=19.62
  later=self.row('bedroom',100.359);later['metrics']['snr_db']=4.61
  self.store.update([first,later],now=101.5)
  self.assertEqual(len(self.decisions()),1);self.assertEqual(len(self.decisions()[0]['candidates']),2)
  self.assertEqual(self.decisions()[0]['winner'],'bathroom')
 def test_late_arrival_after_final_choice_does_not_create_second_winner(self):
  self.store.update([self.row('first')],now=100.3)
  late=self.row('late',100.359);late['metrics']['snr_db']=40
  self.store.update([late],now=100.66)
  d=self.decisions();self.assertEqual(len(d),1);self.assertEqual(d[0]['winner'],'first')
  self.assertTrue(d[0]['candidates'][1]['late_arrival']);self.assertTrue(d[0]['candidates'][1]['excluded_from_decision'])
 def test_new_question_from_same_speaker_is_not_attached_to_old_decision(self):
  self.store.update([self.row('same',token='first')],now=100.3)
  self.store.update([self.row('same',100.4,token='second')],now=100.7)
  self.assertEqual(len(self.decisions()),2)
 def test_audio_stop_diagnostics_survive_early_sample_completion(self):
  sink=Sink();probe=Probe(sink,'generic',clock=lambda:100)
  probe.feed(np.ones(3200,dtype='float32')*.1,True)
  probe.finish(diagnostics={'reason':'audio stopped','transport_gap_ms':840,'decoded_ms':864,'input_ended':False})
  self.store.update(sink.rows,now=100.3)
  capture=self.decisions()[0]['candidates'][0]['capture']
  self.assertEqual(capture['reason'],'audio stopped');self.assertEqual(capture['decoded_ms'],864)
 def test_probe_registration_does_not_require_decodable_pcm(self):
  sink=Sink();probe=Probe(sink,'generic',clock=lambda:100)
  probe.finish(diagnostics={'reason':'audio stopped','decoded_ms':0})
  self.store.update(sink.rows,now=100.3)
  self.assertEqual(self.decisions()[0]['candidates'][0]['capture']['decoded_ms'],0)

 def test_recent_voice_onset_prevents_premature_single_ready_winner(self):
  fast=self.row('office');fast['metrics'].update(snr_db=21.8,ready_mono=101.60,eligible_mono=101.55,first_voice_ms=1490)
  bathroom=self.row('bathroom',100.09);bathroom['metrics'].update(ready=False,ready_mono=None,voice_ms=36,first_voice_ms=1520,snr_db=28)
  self.store.update([fast,bathroom],now=101.68)
  self.assertEqual(self.decisions(),[])
  bathroom['metrics'].update(voice_ms=144,eligible_mono=101.73)
  self.store.update([bathroom],now=101.74)
  self.assertEqual(self.decisions()[0]['winner'],'bathroom')
 def test_unavailable_recent_speech_does_not_hand_victory_to_only_ready_candidate(self):
  a=self.row('ready');a['metrics'].update(eligible_mono=101.5)
  b=self.row('still-pending');b['metrics'].update(ready=False,voice_ms=36,first_voice_ms=1510)
  self.store.update([a,b],now=101.9)
  self.assertEqual(self.decisions()[0]['reason'],'best_available_speech');self.assertEqual(self.decisions()[0]['winner'],'ready')
 def test_voice_onset_is_published_without_40ms_throttle(self):
  clock=[100.];sink=Sink();probe=Probe(sink,'generic',clock=lambda:clock[0])
  probe.feed(np.ones(576,dtype='float32')*.01,False)
  sink.rows.clear();clock[0]=100.001
  probe.feed(np.ones(576,dtype='float32')*.1,True)
  self.assertTrue(any(r.get('metrics',{}).get('voice_ms')==36 for r in sink.rows))
 def test_buffered_streams_are_linked_by_audio_timeline_only_after_capture(self):
  a=self.row('office1',100);a['metrics'].update(ready=True,voice_ms=0,voiced=False)
  b=self.row('office2',101.24)
  self.store.update([a,b],now=102)
  self.store.update([{'kind':'capture','token':'office1','created':time.time(),'metadata':{'capture_ms':5090,'transport_gap_ms':40,'decoded_ms':4752}},
                     {'kind':'capture','token':'office2','created':time.time(),'metadata':{'capture_ms':3724,'transport_gap_ms':66,'decoded_ms':4752}}],now=106)
  linked=[d for d in self.decisions() if d.get('possible_buffered_match')]
  self.assertEqual(len(linked),1);self.assertEqual(linked[0]['possible_buffered_match']['evidence'],'audio_timing_only')

 def test_bathroom_close_lead_gets_refinement_and_can_win_on_stable_windows(self):
  office=self.row('office');office['metrics'].update(snr_db=17.11,voice_ms=216,capture_finished=False)
  bath=self.row('bathroom');bath['metrics'].update(snr_db=19.99,voice_ms=144,ready=False,capture_finished=False)
  self.store.update([office,bath],now=100.3)
  self.assertEqual(self.decisions(),[])
  bath['metrics'].update(voice_ms=324,ready=True,block_snrs=[20,20.2,19.8])
  office['metrics'].update(voice_ms=324,block_snrs=[17,17.1,17.2])
  self.store.update([office,bath],now=100.42)
  d=self.decisions()[0];self.assertEqual(d['winner'],'bathroom');self.assertEqual(d['reason'],'stable_speech_quality')
  self.assertAlmostEqual(d['refinement_ms'],120)
 def test_clear_winner_does_not_wait_for_refinement(self):
  a=self.row('clear');a['metrics'].update(snr_db=30,capture_finished=False)
  b=self.row('other');b['metrics'].update(snr_db=15,capture_finished=False)
  self.store.update([a,b],now=100.3)
  d=self.decisions()[0];self.assertEqual(d['winner'],'clear');self.assertEqual(d['refinement_ms'],0)
 def test_polling_same_metrics_cannot_establish_stability(self):
  a=self.row('one');a['metrics'].update(snr_db=20,capture_finished=False)
  b=self.row('two');b['metrics'].update(snr_db=18,capture_finished=False)
  self.store.update([a,b],now=100.3)
  for now in (100.32,100.34,100.4,100.5):self.store.update([],now=now)
  self.assertEqual(self.decisions(),[])
  self.store.update([],now=100.56)
  d=self.decisions()[0];self.assertEqual(d['winner'],'one');self.assertEqual(d['reason'],'best_available_speech')
 def test_inconsistent_windows_select_one_low_confidence_owner_after_budget(self):
  a=self.row('one');a['metrics'].update(snr_db=20,voice_ms=324,block_snrs=[22,16,22],capture_finished=False)
  b=self.row('two');b['metrics'].update(snr_db=18,voice_ms=324,block_snrs=[18,18,18],capture_finished=False)
  self.store.update([a,b],now=100.3);self.store.update([],now=100.56)
  self.assertEqual(self.decisions()[0]['winner'],'one')
 def test_partial_sample_does_not_reduce_measured_quality(self):
  from speaker_arbitration import score
  full=self.row('full')['metrics'];partial=dict(full,voice_ms=144,ready=False)
  self.assertEqual(score(full),score(partial))
 def test_probe_keeps_collecting_after_initial_sample_for_refinement(self):
  clock=[100.];sink=Sink();probe=Probe(sink,'generic',clock=lambda:clock[0])
  for i in range(10):
   clock[0]=100+i*.08;probe.feed(np.ones(1600,dtype='float32')*.01,False)
  for i in range(6):
   clock[0]=101+i*.1;probe.feed(np.ones(1600,dtype='float32')*.1,True)
   if i==1:self.assertTrue(probe.ready);self.assertFalse(probe.observation_complete)
  final=[r['metrics'] for r in sink.rows if 'metrics' in r][-1]
  self.assertEqual(final['voice_ms'],600);self.assertEqual(len(final['block_snrs']),6)
  self.assertTrue(final['observation_complete'])
 def test_finished_short_utterances_do_not_wait_for_more_audio(self):
  a=self.row('one');a['metrics']['snr_db']=20
  b=self.row('two');b['metrics']['snr_db']=18
  self.store.update([a,b],now=100.3)
  self.assertEqual(self.decisions()[0]['reason'],'best_available_speech')

 def test_early_voice_without_background_cannot_close_group_before_real_question(self):
  office=self.row('office');office['metrics'].update(ready=False,capture_finished=False,voiced=False,voice_ms=0,first_voice_ms=None)
  early=self.row('early',100.1);early['metrics'].update(ready=True,ready_mono=100.55,capture_finished=False,snr_db=None)
  bath=self.row('bathroom',100.17);bath['metrics'].update(ready=False,capture_finished=False,voiced=False,voice_ms=0,first_voice_ms=None)
  self.store.update([office,early,bath],now=100.7)
  self.assertEqual(self.decisions(),[])
  bath['metrics'].update(voiced=True,voice_ms=144,first_voice_ms=1200,snr_db=31,eligible_mono=101.5)
  office['metrics'].update(voiced=True,voice_ms=144,first_voice_ms=1250,snr_db=23,eligible_mono=101.5)
  self.store.update([office,bath],now=101.7)
  self.assertEqual(self.decisions()[0]['winner'],'bathroom')
