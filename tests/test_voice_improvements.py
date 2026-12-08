import asyncio,threading,time,unittest,queue,tempfile,json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch,AsyncMock
import numpy as np
from streaming_voice_activity import SpeechActivity
from speech_endpoint import RelativeEndpoint
from s3_offline import OfflineS3,Turn
from voice_agent_budget import bounded_voice_answer,cancellation_scope,VoiceTurnCancelled,attach_session

def speech_detector(pcm,**kwargs):
    voiced=np.flatnonzero(np.abs(pcm)>.05)
    return [{'start':int(voiced[0]),'end':int(voiced[-1])+1}] if len(voiced) else []

class RollingVoiceTests(unittest.TestCase):
    def test_build_identity_covers_voice_and_arbitration_modules(self):
        from configuration_contract import build_id
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);before=build_id(root)
            (root/'speaker_arbitration.py').write_text('# version one')
            after=build_id(root);self.assertNotEqual(before,after)
            (root/'native_s3_streaming.py').write_text('# voice version')
            self.assertNotEqual(after,build_id(root))

    def test_window_work_stays_bounded_and_absolute_end_survives_silence(self):
        lengths=[]
        def detector(pcm,**kwargs):lengths.append(len(pcm));return speech_detector(pcm)
        activity=SpeechActivity(detector)
        for _ in range(50):activity.feed(np.full(3200,.1,dtype='float32'))
        for _ in range(15):trailing=activity.feed(np.zeros(3200,dtype='float32'))
        self.assertEqual(activity.samples,208000)
        self.assertEqual(activity.first_speech_start,0)
        self.assertEqual(activity.last_speech_end,160000)
        self.assertAlmostEqual(trailing,3)
        self.assertLessEqual(max(lengths),32000)
        self.assertEqual(sum(map(len,activity.chunks)),activity.samples)
        self.assertLess(sum(lengths),sum(range(3200,208001,3200))*.4)

    def test_speech_start_later_than_a_window_has_an_absolute_origin(self):
        activity=SpeechActivity(speech_detector)
        for _ in range(15):activity.feed(np.zeros(3200,dtype='float32'))
        activity.feed(np.full(3200,.1,dtype='float32'))
        self.assertEqual(activity.first_speech_start,48000)
        self.assertEqual(activity.last_speech_end,51200)

    def test_large_input_keeps_early_speech_and_clock(self):
        activity=SpeechActivity(speech_detector)
        trailing=activity.feed(np.r_[np.ones(16000,dtype='float32')*.1,np.zeros(48000,dtype='float32')])
        self.assertEqual(activity.last_speech_end,16000)
        self.assertEqual(activity.samples,64000)
        self.assertEqual(trailing,3)

    def test_invalid_audio_is_rejected_without_advancing_clock(self):
        activity=SpeechActivity(speech_detector)
        with self.assertRaises(ValueError):activity.feed(np.array([float('nan')],dtype='float32'))
        self.assertEqual(activity.samples,0)

class BackgroundEndpointTests(unittest.TestCase):
    def test_transport_reads_endpoint_settings_from_the_selected_speaker(self):
        with tempfile.TemporaryDirectory() as temporary:
            for name,mode,pause in [('first','hybrid',.9),('second','vad',.4)]:
                root=Path(temporary)/name;root.mkdir()
                (root/'speech_preferences.json').write_text(json.dumps({'speech_endpoint_mode':mode,'speech_end_silence':pause}))
                server=OfflineS3(b'',lambda *args:None,speech_stop=True,clock=lambda:100.,endpoint_root=root)
                turn=Turn();turn.last_audio=100.;turn.started=99.;server.turns[1]=turn
                server.tick()
                self.assertEqual(server.endpoint_settings['speech_endpoint_mode'],mode)
                self.assertEqual(server.endpoint_settings['speech_end_silence'],pause)

    def test_near_speech_can_end_with_quieter_speech_still_in_background(self):
        activity=SpeechActivity(lambda pcm,**kwargs:[{'start':0,'end':len(pcm)}])
        activity.feed(np.full(16000,.3,dtype='float32'))
        activity.feed(np.full(9600,.03,dtype='float32'))
        self.assertTrue(activity.background_endpoint(.5))
        self.assertEqual(activity.last_speech_end,activity.samples)  # standard VAD still hears the background

    def test_energy_alone_never_confirms_voice(self):
        activity=SpeechActivity(lambda *args,**kwargs:[])
        activity.feed(np.r_[np.ones(16000,dtype='float32')*.3,np.zeros(16000,dtype='float32')])
        self.assertFalse(activity.background_endpoint(.5))

    def test_single_click_does_not_make_quiet_voice_look_finished(self):
        endpoint=RelativeEndpoint()
        endpoint.feed(np.r_[np.ones(1600)*.9,np.ones(32000)*.03].astype('float32'))
        self.assertFalse(endpoint.finished(.5))
        self.assertAlmostEqual(endpoint.reference,.03,places=5)

    def test_longer_user_pause_is_respected(self):
        endpoint=RelativeEndpoint();endpoint.feed(np.full(16000,.3,dtype='float32'))
        endpoint.feed(np.zeros(11200,dtype='float32'))
        self.assertFalse(endpoint.finished(1.0))
        endpoint.feed(np.zeros(4800,dtype='float32'))
        self.assertTrue(endpoint.finished(1.0))

    def test_observation_does_not_end_the_turn_but_hybrid_can(self):
        for mode,expected in [('observe',False),('vad',False),('hybrid',True)]:
            with self.subTest(mode=mode):
                server=OfflineS3(b'',lambda *args:None,speech_stop=True,clock=lambda:100.)
                server.endpoint_settings['speech_endpoint_mode']=mode;server.endpoint_checked_at=100.
                activity=SpeechActivity(lambda pcm,**kwargs:[{'start':0,'end':len(pcm)}])
                activity.feed(np.full(16000,.3,dtype='float32'));activity.feed(np.full(9600,.03,dtype='float32'))
                turn=Turn();turn.activity=activity;turn.started=98.;turn.last_audio=100.;turn.last_voice=100.;turn.voiced=True
                server.turns[1]=turn
                with patch.object(server,'finish') as finish:server.tick()
                self.assertEqual(finish.called,expected)
                if expected:finish.assert_called_once_with(1,'speech faded into background')

class CancellationTests(unittest.TestCase):
    def test_cancelled_turn_never_starts_an_action(self):
        action=Mock()
        with cancellation_scope(lambda:True),self.assertRaises(VoiceTurnCancelled):bounded_voice_answer(action)()
        action.assert_not_called()

    def test_cancelled_inflight_turn_closes_session_without_replay(self):
        cancelled=threading.Event();release=threading.Event();entered=threading.Event();session=Mock();calls=[]
        def action():
            calls.append(1);attach_session(session);entered.set();release.wait(2);return 'late'
        def cancel():entered.wait(1);cancelled.set()
        thread=threading.Thread(target=cancel);thread.start()
        try:
            with cancellation_scope(cancelled.is_set),self.assertRaises(VoiceTurnCancelled):bounded_voice_answer(action)()
        finally:release.set();thread.join()
        session.close.assert_called_once();self.assertEqual(calls,[1])

    def test_cancellation_scope_does_not_leak_into_the_next_turn(self):
        with cancellation_scope(lambda:True):
            with self.assertRaises(VoiceTurnCancelled):bounded_voice_answer(lambda:'wrong')()
        self.assertEqual(bounded_voice_answer(lambda:'next')(),'next')

    def test_endpoint_mode_validation(self):
        from speech_preferences import validate
        for mode in ('vad','observe','hybrid'):self.assertEqual(validate({'speech_endpoint_mode':mode})['speech_endpoint_mode'],mode)
        with self.assertRaises(ValueError):validate({'speech_endpoint_mode':'unknown'})
        self.assertEqual(validate({})['speech_delivery_mode'],'buffered')
        self.assertEqual(validate({'speech_delivery_mode':'streamed'})['speech_delivery_mode'],'streamed')
        with self.assertRaises(ValueError):validate({'speech_delivery_mode':'unknown'})

    def test_new_metrics_never_include_arbitrary_nested_text(self):
        from privacy import metric
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)/'app';root.mkdir()
            metric(root,'native',{'endpoint':{'vad_calls':5,'question':'private question','background_reference_rms':float('nan')},
                'streamed_audio':{'duration':2,'answer':'private answer'},'speech_delivery_mode':'streamed'})
            raw=(root.parent/'logs/native_turns.jsonl').read_text();row=json.loads(raw)
            self.assertNotIn('private',raw);self.assertEqual(row['endpoint'],{'vad_calls':5})
            self.assertEqual(row['streamed_audio'],{'duration':2})

    def test_intentional_cancellation_is_not_an_ai_failure_in_the_panel(self):
        from privacy import metric
        from panel_data import turns
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)/'app';root.mkdir();started=time.time()-1
            metric(root,'codex',{'backend':'openai','success':False})
            metric(root,'native',{'started':started,'stream':3,'delivery':'cancelled','elapsed_seconds':1,'times_seconds':{}})
            row=turns(root,include_devices=False)[0]
            self.assertEqual(row['event'],'voice_cancelled');self.assertEqual(row['route'],'local_event')
            self.assertFalse(row['ai_error'])

    def test_api_answer_cancelled_after_model_output_never_dispatches_a_tool(self):
        from openai_api_backend import run_turn
        cancelled=threading.Event()
        async def response(**kwargs):
            cancelled.set()
            return SimpleNamespace()
        client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(side_effect=response)))
        session=SimpleNamespace(call_tool=AsyncMock())
        with self.assertRaises(VoiceTurnCancelled):
            asyncio.run(run_turn(client,session,[],{'model':'synthetic','web_search':False},'',[],
                {'reasoning_effort':'low'},{'api_requests':0},cancel_check=cancelled.is_set))
        session.call_tool.assert_not_awaited()

    def test_api_wait_cancellation_releases_the_pending_turn(self):
        from openai_api_backend import Runtime
        runtime=Runtime.__new__(Runtime);runtime.ready=threading.Event();runtime.ready.set()
        runtime.pending_lock=threading.Lock();runtime.pending=set();runtime.closed=False
        runtime.requests=queue.Queue();runtime.close=Mock();cancelled=threading.Event()
        def enqueue(function,*args):function(*args);cancelled.set()
        runtime.loop=SimpleNamespace(call_soon_threadsafe=enqueue)
        with cancellation_scope(cancelled.is_set),self.assertRaises(VoiceTurnCancelled):runtime.ask()
        self.assertTrue(runtime.requests.get_nowait()[-1].cancelled())
        self.assertEqual(runtime.pending,set());runtime.close.assert_called_once()

    def test_api_reported_timeout_is_not_mistaken_for_a_poll_timeout(self):
        from openai_api_backend import Runtime
        runtime=Runtime.__new__(Runtime);runtime.ready=threading.Event();runtime.ready.set()
        runtime.pending_lock=threading.Lock();runtime.pending=set();runtime.closed=False
        runtime.requests=queue.Queue();runtime.close=Mock()
        runtime.loop=SimpleNamespace(call_soon_threadsafe=lambda function,request:request[-1].set_exception(TimeoutError('synthetic')))
        started=time.monotonic()
        with self.assertRaises(TimeoutError):runtime.ask()
        self.assertLess(time.monotonic()-started,.5);runtime.close.assert_called_once()
