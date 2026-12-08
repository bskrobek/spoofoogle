import json,queue,sqlite3,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import numpy as np
from acoustic_utterance import describe,correlate,Store,Observer,Recorder,factory,snapshot,observe_native
from speaker_arbitration import db_path

def speech(seed=4):
    rng=np.random.default_rng(seed);blocks=64;n=blocks*640+512
    frequencies=(190,320,500,800,1250,2000,3100,4700,6900)
    envelope=np.exp(.8*np.sin(np.arange(blocks)*.43)+.4*np.sin(np.arange(blocks)*.17))
    amplitudes=np.stack([np.convolve(rng.normal(size=blocks),np.ones(3)/3,mode='same') for _ in frequencies],axis=1)
    pcm=np.zeros(n)
    for band,frequency in enumerate(frequencies):
        gains=.008*np.exp(amplitudes[:,band])*envelope
        gains=np.r_[np.repeat(gains,640),np.repeat(gains[-1],512)]
        pcm+=gains*np.sin(np.arange(n)*2*np.pi*frequency/16000)
    return pcm.astype('float32')

def activity(pcm,start=0):
    return SimpleNamespace(chunks=[pcm],first_speech_start=start,last_speech_end=len(pcm),samples=len(pcm))

class AcousticTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.app=Path(self.tmp.name)/'app';self.app.mkdir()
        (self.app/'linux_network.json').write_text('{}')
        (self.app/'speaker_arbitration.json').write_text('{"mode":"active"}')
        self.store=Store(db_path(self.app))

    def event(self,token,speaker,finished,source='wake',descriptor=None):
        return {'token':token,'speaker':speaker,'created':time.time(),'started':100.,
                'finished':finished,'source':source,'descriptor':descriptor}

    def test_constant_gain_and_microphone_filter_preserve_audio_candidate(self):
        pcm=speech()
        filtered=np.convolve(pcm,[.05,.25,.4,.25,.05],mode='same').astype('float32')*.08
        result=correlate(describe(activity(pcm)),describe(activity(filtered)))
        self.assertEqual(result['verdict'],'candidate')
        self.assertGreater(result['spectral_score'],.9)

    def test_vad_boundary_offset_is_aligned_using_audio_not_receipt_time(self):
        pcm=speech()
        result=correlate(describe(activity(pcm)),describe(activity(pcm,start=4*640)))
        self.assertEqual(result['verdict'],'candidate')
        self.assertEqual(abs(result['alignment_ms']),160)

    def test_same_rhythm_with_different_spectral_content_is_rejected(self):
        result=correlate(describe(activity(speech(4))),describe(activity(speech(91))))
        self.assertEqual(result['verdict'],'different')

    def test_silence_flat_noise_and_short_audio_do_not_invent_identity(self):
        for pcm in (np.zeros(32000,dtype='float32'),np.random.default_rng(1).normal(0,.01,32000).astype('float32'),speech()[:10000]):
            self.assertIsNone(describe(activity(pcm)))

    def test_descriptor_is_bounded_and_contains_no_audio(self):
        descriptor=describe(activity(np.tile(speech(),4)))
        self.assertLessEqual(len(descriptor['bands']),150)
        self.assertTrue(descriptor['clipped'])
        self.assertNotIn('pcm',descriptor);self.assertNotIn('text',descriptor)
        self.assertTrue(all(-48<=v<=48 for row in descriptor['bands'] for v in row))

    def test_followup_and_buffered_wake_share_registry_and_observation(self):
        descriptor=describe(activity(speech()))
        self.store.record(self.event('bath','bathroom',100,'continuation',descriptor))
        self.store.record(self.event('office','office',103,'wake',descriptor))
        result=snapshot(self.app)
        self.assertEqual({row['source'] for row in result['turns']},{'wake','continuation'})
        self.assertEqual(result['comparisons'][0]['verdict'],'candidate')
        self.assertEqual(result['comparisons'][0]['receiver_offset_ms'],3000)
        self.assertFalse(result['can_suppress']);self.assertEqual(result['mode'],'observe')

    def test_later_repeated_audio_outside_search_window_is_not_combined(self):
        descriptor=describe(activity(speech()))
        self.store.record(self.event('one','bath',100,descriptor=descriptor))
        self.store.record(self.event('two','office',110,descriptor=descriptor))
        self.assertEqual(snapshot(self.app)['comparisons'],[])

    def test_registration_never_opens_database_on_audio_thread(self):
        recorder=Mock()
        with patch('sqlite3.connect',side_effect=AssertionError('audio thread must not open SQLite')):
            observer=Observer(recorder,'bath','continuation')
        self.assertEqual(recorder.submit.call_args.args[0]['source'],'continuation')
        recorder.submit.reset_mock()
        observer.finish(activity(speech()),100,True);observer.finish(activity(speech()),100,True)
        recorder.submit.assert_called_once()

    def test_full_queue_drops_observation_without_blocking_voice(self):
        recorder=Recorder.__new__(Recorder);recorder.queue=queue.Queue(maxsize=1)
        recorder.submit({'token':'first'});recorder.submit({'token':'second'})
        self.assertEqual(recorder.queue.get_nowait()['token'],'first')

    def test_old_observations_are_pruned(self):
        event=self.event('old','bath',100);event['created']=time.time()-601
        self.store.record(event)
        self.assertEqual(snapshot(self.app)['turns'],[])

    def test_observation_can_be_disabled_and_never_activates_suppression(self):
        (self.app/'speaker_arbitration.json').write_text('{"mode":"active","acoustic_observation":false}')
        with patch('acoustic_utterance.Recorder') as recorder:
            self.assertIsNone(factory(self.app));recorder.assert_not_called()
        self.assertFalse(snapshot(self.app)['can_suppress'])

    def test_snapshot_does_not_export_feature_vectors(self):
        self.store.record(self.event('one','bath',100,descriptor=describe(activity(speech()))))
        result=json.dumps(snapshot(self.app))
        self.assertNotIn('bands',result);self.assertNotIn('energy',result)

    def test_feature_comparison_does_not_hold_live_arbitration_writer_lock(self):
        descriptor=describe(activity(speech()))
        self.store.record(self.event('one','bath',100,descriptor=descriptor))
        def verify(left,right):
            with sqlite3.connect(db_path(self.app),timeout=0) as writer:
                writer.execute('BEGIN IMMEDIATE');writer.rollback()
            return correlate(left,right)
        with patch('acoustic_utterance.correlate',side_effect=verify) as compare:
            self.store.record(self.event('two','office',103,descriptor=descriptor))
            compare.assert_called_once()
        self.assertEqual(snapshot(self.app)['comparisons'][0]['verdict'],'candidate')

    def test_missing_online_vad_is_backfilled_with_final_vad_under_same_token(self):
        recorder=Mock();observer=Observer(recorder,'primary','continuation')
        observer.finish(SimpleNamespace(first_speech_start=None,last_speech_end=0),100,True)
        context=observer.context();self.assertTrue(context['native_needed'])
        online=recorder.submit.call_args.args[0]
        self.assertEqual(online['descriptor']['status'],'no_vad')
        self.store.record(online)
        pcm=speech()
        with patch('acoustic_utterance._recorder',return_value=recorder):
            observe_native(self.app,context,pcm,[{'start':0,'end':len(pcm)}],100,True)
        final=recorder.submit.call_args.args[0]
        self.assertEqual(final['token'],online['token'])
        self.store.record(final)
        turns=snapshot(self.app)['turns']
        self.assertEqual(len(turns),1);self.assertGreater(turns[0]['frames'],20)
        self.assertEqual(turns[0]['stage'],'final_vad');self.assertEqual(turns[0]['status'],'ok')
        self.store.record(online)
        self.assertEqual(snapshot(self.app)['turns'][0]['stage'],'final_vad')

    def test_short_final_speech_is_explicitly_insufficient_not_a_match(self):
        recorder=Mock();observer=Observer(recorder,'primary','continuation')
        with patch('acoustic_utterance._recorder',return_value=recorder):
            observe_native(self.app,observer.context(),speech(),[{'start':0,'end':5000}],100,True)
        event=recorder.submit.call_args.args[0]
        self.assertEqual(event['descriptor']['status'],'short_speech')
        self.assertEqual(event['descriptor']['version'],0)
        self.assertIsNone(correlate(event['descriptor'],describe(activity(speech()))))

    def test_native_fallback_cannot_change_another_speakers_observation(self):
        observer=Observer(Mock(),'5555666677778888','wake')
        with patch('acoustic_utterance._recorder') as get_recorder:
            observe_native(self.app,observer.context(),speech(),[{'start':0,'end':32000}],100,False)
        get_recorder.assert_not_called()

    def test_revised_observation_threshold_accepts_cross_microphone_distortion(self):
        rng=np.random.default_rng(42)
        original=rng.normal(size=(80,9))
        distorted=.75*original+np.sqrt(1-.75**2)*rng.normal(size=(80,9))
        energy=rng.normal(size=80).tolist()
        left={'version':1,'bands':original.tolist(),'energy':energy}
        right={'version':1,'bands':distorted.tolist(),'energy':energy}
        result=correlate(left,right)
        self.assertGreater(result['spectral_score'],.65);self.assertLess(result['spectral_score'],.88)
        self.assertEqual(result['verdict'],'candidate');self.assertEqual(result['policy_version'],2)

    def test_high_spectral_similarity_without_energy_agreement_is_not_a_candidate(self):
        descriptor=describe(activity(speech()))
        changed=dict(descriptor,energy=np.random.default_rng(90).normal(size=len(descriptor['energy'])).tolist())
        self.assertEqual(correlate(descriptor,changed)['verdict'],'different')

class AcousticTransportTests(unittest.TestCase):
    def test_followup_registers_without_entering_existing_wake_election(self):
        from s3_offline import OfflineS3,Turn
        observer=Mock();make=Mock(return_value=observer);wake=Mock()
        server=OfflineS3(b'',Mock(),acoustic_factory=make,arbitration_factory=wake)
        server._audio(Turn(followup=True),b'payload')
        make.assert_called_once_with('continuation');wake.assert_not_called()

    def test_observation_failure_cannot_prevent_question_callback(self):
        import test_arbitration_gate as base
        case=base.ProtocolGateTests()
        server,callback,probe=case.server({'action':'allow','reason':'selected_speaker'})
        observer=Mock();observer.finish.side_effect=RuntimeError('observer unavailable')
        server.turns[1].acoustic_observer=observer
        server.finish(1,'speech followed by silence')
        callback.assert_called_once()

    def test_controlled_device_test_bypasses_both_observers(self):
        import threading
        from s3_offline import run_offline_s3
        stop=threading.Event();stop.set()
        with patch('acoustic_utterance.factory') as make:
            run_offline_s3(Mock(),Mock(),b'',stop_event=stop,arbitration_enabled=False)
        make.assert_not_called()
