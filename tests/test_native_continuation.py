"""Native continuation units: synthetic PCM and mocked VAD/model/API/SAPI/audio.

No WhisperModel initialization, external request, speech synthesis or playback.
Uses the production canonical-frame helper and real ConversationMemory.
"""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch, ANY
import wave

import numpy as np
import native_engine
from conversation_memory import ConversationMemory
from cast_offline_reference_sender import canonical_frame
from s3_offline import GrpcReader, _grpc, _vi


class RecordingOutput:
    def __init__(self):
        self.frames = []

    def sendall(self, frame):
        if len(frame) < 9 or len(frame) != int.from_bytes(frame[:3], 'big') + 9:
            raise AssertionError('Incomplete canonical output frame')
        self.frames.append(frame)


class NativeContinuationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='native-continuation-unit-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(native_engine, 'ROOT', self.root))
        self.whisper_constructor = self.stack.enter_context(patch.object(native_engine, 'WhisperModel'))
        self.pcm = np.zeros(16000, dtype=np.float32)
        self.decode = self.stack.enter_context(patch.object(native_engine, 'decode_flac', return_value=self.pcm))
        self.stack.enter_context(patch.object(native_engine, 'flac_headers', return_value=[0]))
        self.vad = self.stack.enter_context(patch.object(native_engine, 'get_speech_timestamps'))
        self.answer = self.stack.enter_context(patch.object(native_engine, 'answer', return_value='Dziewięć.'))
        self.sapi = self.stack.enter_context(patch.object(native_engine.subprocess, 'run', side_effect=self.fake_sapi))
        self.send_audio = self.stack.enter_context(patch('native_s3_speaker.send_audio', side_effect=self.fake_send))
        self.engine = native_engine.Engine.__new__(native_engine.Engine)
        self.engine.lock = threading.Lock()
        self.engine.header = b'fake-flac-header'
        self.engine.model = Mock()
        self.engine.model.transcribe.return_value = ([SimpleNamespace(text='A dodać dwa?')], None)
        self.engine.memory = ConversationMemory(max_turns=4, idle_timeout=300)
        self.engine.memory.add('Ile to trzy plus cztery?', 'Siedem.')
        self.engine._closed = False
        self.previous = self.engine.memory.messages()
        self.output = RecordingOutput()
        self.stream = 3
        audio_field = b'\x0a\x04fake'
        message = _vi((293101 << 3) | 2) + _vi(len(audio_field)) + audio_field
        self.request = canonical_frame(0, self.stream, _grpc(message))

    @staticmethod
    def fake_sapi(command, **kwargs):
        # Produce an actual, nonempty synthetic WAV; never launch PowerShell.
        target = Path(command[command.index('-OutputPath') + 1])
        with wave.open(str(target), 'wb') as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(24000)
            wav.writeframes(b'\x00\x00' * 240)
        return SimpleNamespace(returncode=0, stderr=b'')

    @staticmethod
    def fake_send(output, stream, wav_path, text=None,processing_started=False,timer_operation=None):
        if not Path(wav_path).is_file():
            raise AssertionError('WAV must exist during native submission')
        output.sendall(canonical_frame(0, stream, _grpc(b'\x08\x01')))
        output.sendall(canonical_frame(1, stream, flags=5))

    def report(self):
        path=self.root/'logs'/'native_turns.jsonl'
        report=json.loads(path.read_text(encoding='utf-8').splitlines()[-1])
        self.assertNotIn('question',report)
        self.assertNotIn('answer',report)
        return report

    def assert_terminal_frames(self):
        self.assertEqual([frame[3] for frame in self.output.frames][-2:], [0, 1])
        for frame in self.output.frames:
            self.assertEqual(int.from_bytes(frame[5:9], 'big'), self.stream)
        parsed = GrpcReader().feed(self.output.frames[-2][9:])
        self.assertEqual(parsed[-1][1], [(1, 0, 1)])

    def test_followup_and_other_speakers_wake_do_not_both_call_ai(self):
        (self.root/'linux_network.json').write_text('{}')
        (self.root/'speaker_arbitration.json').write_text('{"mode":"active"}')
        self.vad.return_value=[{'start':1000,'end':9000}]
        self.output.capture_ended_at=100.
        self.engine.continuation(self.request,self.output,self.stream,0)
        self.answer.assert_called_once()
        self.send_audio.assert_called_once()
        before=self.engine.memory.messages()
        worker=self.root.parent/self.root.name/'runtime/device_agents/5555666677778888/app'
        worker.mkdir(parents=True)
        (worker/'linux_network.json').symlink_to(self.root/'linux_network.json')
        other=RecordingOutput();other.capture_ended_at=100.1
        with patch.object(native_engine,'ROOT',worker):
            self.engine.question(self.request,other,self.stream,0)
        self.answer.assert_called_once();self.send_audio.assert_called_once()
        self.assertEqual(self.engine.memory.messages(),before)
        report=json.loads((worker.parent/'logs/native_turns.jsonl').read_text().splitlines()[-1])
        self.assertEqual(report['delivery'],'quiet_end')
        self.assertEqual(report['arbitration_reason'],'duplicate_recognized_utterance')

    def test_acoustic_observation_reuses_existing_final_vad_once(self):
        regions=[{'start':1000,'end':9000}];self.vad.return_value=regions
        self.output.capture_ended_at=100.
        self.output.acoustic_context={'token':'a'*32,'native_needed':True}
        with patch.object(native_engine,'observe_acoustic_native') as observe:
            self.engine.continuation(self.request,self.output,self.stream,0)
        observe.assert_called_once()
        self.assertIs(observe.call_args.args[2],self.pcm)
        self.assertIs(observe.call_args.args[3],regions)
        self.assertEqual(observe.call_args.args[4:],(100.,True))
        self.assertEqual(self.vad.call_count,1)

    def test_different_transcripts_cannot_create_same_timer_on_two_speakers(self):
        from mini_timers import Store
        app=self.root/'app';app.mkdir()
        (app/'linux_network.json').write_text('{}')
        (app/'speaker_arbitration.json').write_text('{"mode":"active"}')
        settings='{"enabled":true,"native_voice":true,"native_only":true}'
        (app/'timer_settings.json').write_text(settings)
        other_app=self.root/'runtime/device_agents/5555666677778888/app';other_app.mkdir(parents=True)
        (other_app/'linux_network.json').symlink_to(app/'linux_network.json')
        (other_app/'timer_settings.json').write_text(settings)
        self.vad.return_value=[{'start':1000,'end':15000}]
        self.output.capture_ended_at=100.
        self.engine.model.transcribe.return_value=([SimpleNamespace(text='Ustaw timer minutę.')],None)
        with patch.object(native_engine,'ROOT',app):self.engine.question(self.request,self.output,self.stream,0)
        other=RecordingOutput();other.capture_ended_at=100.1
        self.engine.model.transcribe.return_value=([SimpleNamespace(text='Ustaw ta imerna minutę.')],None)
        with patch.object(native_engine,'ROOT',other_app):self.engine.question(self.request,other,self.stream,0)
        self.assertEqual(sum(len(Store(folder).list()) for folder in (app,other_app)),1)
        self.send_audio.assert_called_once();self.answer.assert_not_called()
        report=json.loads((other_app.parent/'logs/native_turns.jsonl').read_text().splitlines()[-1])
        self.assertEqual(report['arbitration_reason'],'duplicate_timer_command')
        self.assertEqual(report['delivery'],'quiet_end')

    def test_streamed_mode_uses_sentence_chunks_without_a_complete_wav(self):
        self.vad.return_value=[{'start':1000,'end':9000}]
        (self.root/'speech_preferences.json').write_text(json.dumps({'speech_delivery_mode':'streamed'}))
        self.engine.speech_worker=SimpleNamespace(chunks=Mock(return_value=iter([])),voice_id='synthetic')
        def send(output,stream,chunks,**kwargs):
            output.sendall(canonical_frame(0,stream,_grpc(b'\x08\x01')))
            output.sendall(canonical_frame(1,stream,flags=5))
            return {'duration':1,'first_audio_submission_seconds':.1}
        with patch('native_s3_streaming.send_chunks',side_effect=send) as streamed:
            self.engine.question(self.request,self.output,self.stream,0)
        streamed.assert_called_once();self.send_audio.assert_not_called();self.sapi.assert_not_called()
        self.assertEqual(self.report()['speech_delivery_mode'],'streamed')
        self.assertEqual(self.report()['delivery'],'submitted')

    def test_ai_result_after_stream_cancel_is_not_spoken_or_added_to_memory(self):
        self.vad.return_value=[{'start':1000,'end':9000}]
        cancelled=[False];self.output.cancelled=lambda:cancelled[0]
        def answer(*args,**kwargs):cancelled[0]=True;return 'Spóźniona odpowiedź.'
        self.answer.side_effect=answer
        self.engine.question(self.request,self.output,self.stream,0)
        self.sapi.assert_not_called();self.send_audio.assert_not_called()
        self.assertEqual(self.engine.memory.messages(),self.previous)
        self.assertEqual(self.report()['delivery'],'cancelled')

    def test_native_probe_cancel_after_retry_uses_local_spoken_confirmation(self):
        self.vad.return_value = [{'start': 1000, 'end': 9000}]
        self.engine.model.transcribe.side_effect = [
            ([SimpleNamespace(text='Anului test natywnego Taimera.')],None),
            ([SimpleNamespace(text='Anuluj, test, natywnego, timera.')],None)]
        def dispatch(question,**kwargs):
            kwargs['retry_transcription']()
            self.fail('Claimed native cancellation must leave normal dispatcher')
        self.answer.side_effect=dispatch
        message=_grpc(b'\x0a\x12timer.REMOVE_TIMER')
        with patch('native_timer_probe.consume',side_effect=[None,(message,'a'*32)]) as consume:
            self.engine.question(self.request,self.output,self.stream,0)
        self.assertEqual(consume.call_args_list[1].args[0],'Anuluj, test, natywnego, timera.')
        self.sapi.assert_called_once()
        self.send_audio.assert_called_once()
        self.assertEqual(self.send_audio.call_args.kwargs['text'],'Wysyłam polecenie wyłączenia timera.')
        self.assertEqual(self.send_audio.call_args.kwargs['timer_operation'],message)
        self.assert_terminal_frames()
        self.assertEqual(self.report()['delivery'],'submitted')

    def test_active_native_timer_stop_gets_spoken_confirmation(self):
        self.vad.return_value=[{'start':1000,'end':9000}]
        self.engine.model.transcribe.return_value=([SimpleNamespace(text='STOP')],None)
        message=_grpc(b'\x0a\x12timer.REMOVE_TIMER')
        with patch('native_timer_probe.consume',return_value=(message,'a'*32)):
            self.engine.question(self.request,self.output,self.stream,0)
        self.answer.assert_not_called()
        self.sapi.assert_called_once()
        self.assertEqual(self.send_audio.call_args.kwargs['text'],'Wysyłam polecenie wyłączenia timera.')
        self.assertEqual(self.send_audio.call_args.kwargs['timer_operation'],message)
        self.assert_terminal_frames()
        self.assertEqual(self.report()['delivery'],'submitted')

    def test_failed_native_removal_is_not_committed(self):
        from mini_timers import Store
        from native_timer_probe import Removal
        self.vad.return_value=[{'start':1000,'end':9000}]
        store=Store(self.root);key=store.add(60,backend='native')
        result=Removal(_grpc(b'\x0a\x12timer.REMOVE_TIMER'),[key])
        self.send_audio.side_effect=OSError('synthetic output failure')
        with patch('native_timer_probe.consume',return_value=result):
            with self.assertRaises(OSError):self.engine.question(self.request,self.output,self.stream,0)
        self.assertEqual(store.active()[0]['state'],'pending')
        self.assertNotEqual(self.report()['native_timer_delivery'],'submitted')

    def test_submitted_native_removal_remains_unconfirmed_and_retryable(self):
        from mini_timers import Store
        from native_timer_probe import Removal
        self.vad.return_value=[{'start':1000,'end':9000}]
        store=Store(self.root);key=store.add(60,backend='native')
        result=Removal(_grpc(b'\x0a\x12timer.REMOVE_TIMER'),[key])
        with patch('native_timer_probe.consume',return_value=result):
            self.engine.question(self.request,self.output,self.stream,0)
        self.assertEqual(store.active()[0]['state'],'cancel_requested')
        self.assertEqual(self.report()['native_timer_delivery'],'submitted')

    def test_native_timer_create_gets_spoken_confirmation_without_ai(self):
        self.vad.return_value=[{'start':1000,'end':9000}]
        message=_grpc(b'\x0a\x12timer.CREATE_TIMER')
        with patch('native_timer_probe.consume',return_value=(message,'a'*32)):
            self.engine.question(self.request,self.output,self.stream,0)
        self.answer.assert_not_called()
        self.sapi.assert_called_once()
        self.assertEqual(self.send_audio.call_args.kwargs['text'],'Timer ustawiony.')
        self.assertEqual(self.send_audio.call_args.kwargs['timer_operation'],message)
        self.assert_terminal_frames()

    def test_silent_continuation_ends_without_model_api_or_sapi(self):
        self.vad.return_value = []
        self.engine.continuation(self.request, self.output, self.stream, 0)
        self.whisper_constructor.assert_not_called()
        self.engine.model.transcribe.assert_not_called()
        self.answer.assert_not_called()
        self.sapi.assert_not_called()
        self.send_audio.assert_not_called()
        self.assert_terminal_frames()
        self.assertEqual(self.engine.memory.messages(), self.previous)
        report = self.report()
        self.assertEqual(report['delivery'], 'quiet_end')
        self.assertEqual(report['quiet_end_reason'], 'no speech')
        self.assertTrue(report['terminal_submitted'])
        self.assertFalse(report['playback_confirmed'])

    def test_spoken_continuation_passes_history_and_commits_after_submission(self):
        self.vad.return_value = [{'start': 1000, 'end': 9000}]
        self.engine.continuation(self.request, self.output, self.stream, 0)
        self.whisper_constructor.assert_not_called()
        self.answer.assert_called_once_with('A dodać dwa?', history=self.previous,retry_transcription=ANY)
        self.assertEqual(len(self.engine.model.transcribe.call_args.args[0]), len(self.pcm))
        command = self.sapi.call_args.args[0]
        self.assertEqual(command[command.index('-LeadInMs') + 1], '0')
        self.assertEqual(self.sapi.call_args.kwargs['timeout'], 30)
        self.send_audio.assert_called_once()
        self.assertEqual(self.send_audio.call_args.kwargs['text'], 'Dziewięć.')
        self.assert_terminal_frames()
        self.assertEqual(self.engine.memory.messages(), self.previous + [
            {'role': 'user', 'content': 'A dodać dwa?'},
            {'role': 'assistant', 'content': 'Dziewięć.'}])
        report = self.report()
        self.assertEqual(report['delivery'], 'submitted')
        self.assertEqual(report['history_messages'], 2)
        self.assertTrue(report['continuation'])
        self.assertTrue(report['terminal_submitted'])
        self.assertFalse(report['playback_confirmed'])

    def test_processing_prelude_is_sent_before_bounded_whisper_decode(self):
        self.vad.return_value = [{'start': 1000, 'end': 9000}]
        def decode(pcm, **kwargs):
            self.assertTrue(self.output.frames, 'Processing must start before STT')
            self.assertEqual(kwargs['temperature'], 0)
            self.assertEqual(kwargs['max_new_tokens'], 128)
            self.assertFalse(kwargs['condition_on_previous_text'])
            self.assertEqual(kwargs['beam_size'], 3)
            self.assertIn('w gabinecie', kwargs['initial_prompt'])
            return iter([SimpleNamespace(text='A dodać dwa?')]), None
        self.engine.model.transcribe.side_effect = decode
        self.engine.continuation(self.request, self.output, self.stream, 0)
        self.answer.assert_called_once()
        self.assert_terminal_frames()

    def test_empty_recognition_stops_processing_before_quiet_terminal(self):
        self.vad.return_value = [{'start': 1000, 'end': 9000}]
        self.engine.model.transcribe.return_value = ([SimpleNamespace(text=' ')], None)
        self.engine.continuation(self.request, self.output, self.stream, 0)
        self.answer.assert_not_called()
        self.send_audio.assert_not_called()
        self.assert_terminal_frames()
        self.assertEqual(self.report()['quiet_end_reason'], 'no recognized speech')

    def test_submission_failure_propagates_and_does_not_commit_history(self):
        self.vad.return_value = [{'start': 1000, 'end': 9000}]
        self.send_audio.side_effect = RuntimeError('synthetic native submission failure')
        with self.assertLogs(level='ERROR'):
            with self.assertRaisesRegex(RuntimeError, 'synthetic native submission failure'):
                self.engine.continuation(self.request, self.output, self.stream, 0)
        self.whisper_constructor.assert_not_called()
        self.assertEqual(self.engine.memory.messages(), self.previous)
        self.assertTrue(all(frame[3]==0 for frame in self.output.frames))
        report = self.report()
        self.assertEqual(report['delivery'], 'not_submitted')
        self.assertEqual(report['error_type'],'RuntimeError')
        self.assertFalse(report['terminal_submitted'])

    def test_new_whisper_vocabulary_is_used_without_model_reload(self):
        (self.root/'speech_preferences.json').write_text(json.dumps({'whisper_prompt':'Nowy słownik: pracownia.'}),encoding='utf-8')
        self.vad.return_value=[{'start':1000,'end':9000}]
        self.engine.continuation(self.request,self.output,self.stream,0)
        self.assertEqual(self.engine.model.transcribe.call_args.kwargs['initial_prompt'],'Nowy słownik: pracownia.')
        self.whisper_constructor.assert_not_called()


    def test_stop_command_ends_locally_and_clears_context_without_ai_or_tts(self):
        self.vad.return_value=[{'start':1000,'end':9000}]
        self.engine.model.transcribe.return_value=([SimpleNamespace(text='STOP!')],None)
        self.output.end_conversation=Mock()
        with patch('ha_local_assist.clear_context') as ha_clear,patch('codex_session.clear_context') as ai_clear:
            self.engine.continuation(self.request,self.output,self.stream,0)
        self.answer.assert_not_called();self.sapi.assert_not_called();self.send_audio.assert_not_called()
        ha_clear.assert_called_once();ai_clear.assert_called_once();self.output.end_conversation.assert_called_once()
        self.assertEqual(self.engine.memory.messages(),[])
        self.assert_terminal_frames()
        self.assertEqual(self.report()['quiet_end_reason'],'conversation end command')


    def test_initial_silence_cannot_call_ai_or_ha(self):
        self.vad.return_value = []
        self.engine.question(self.request, self.output, self.stream, 0)
        self.engine.model.transcribe.assert_not_called()
        self.answer.assert_not_called()
        self.assert_terminal_frames()
        self.assertEqual(self.report()['quiet_end_reason'], 'no speech')

    def test_low_confidence_prompt_hallucination_cannot_dispatch(self):
        self.vad.return_value = [{'start': 1000, 'end': 9000}]
        self.engine.model.transcribe.return_value = ([SimpleNamespace(
            text='Wyłącz światła w kuchni', no_speech_prob=0.9,
            avg_logprob=-1.5, compression_ratio=1.0)], None)
        self.engine.question(self.request, self.output, self.stream, 0)
        self.answer.assert_not_called()
        self.sapi.assert_not_called()
        self.assert_terminal_frames()


    def test_uncertain_speech_asks_to_repeat_without_dispatch_or_memory_commit(self):
        self.vad.return_value = [{'start': 1000, 'end': 9000}]
        self.engine.model.transcribe.return_value = ([SimpleNamespace(
            text='Niepewne polecenie', no_speech_prob=0.1,
            avg_logprob=-1.2, compression_ratio=1.0)], None)
        self.engine.question(self.request, self.output, self.stream, 0)
        self.answer.assert_not_called()
        self.assertEqual(self.engine.memory.messages(), self.previous)
        self.assertIn('Powtórz', self.send_audio.call_args.kwargs['text'])
        self.assert_terminal_frames()


    def test_retry_uses_same_pcm_with_beam_five_and_commits_selected_text(self):
        self.vad.return_value=[{'start':1000,'end':9000}]
        self.engine.model.transcribe.side_effect=[
            ([SimpleNamespace(text='temperatura wygabina')],None),
            ([SimpleNamespace(text='Jaka jest temperatura w gabinecie?',avg_logprob=-0.3,no_speech_prob=0.01,compression_ratio=1.0)],None)]
        def route(text,history,retry_transcription):
            self.assertEqual(retry_transcription(),'Jaka jest temperatura w gabinecie?')
            return 'Dwadzieścia stopni.'
        self.answer.side_effect=route
        self.engine.question(self.request,self.output,self.stream,0)
        first,second=self.engine.model.transcribe.call_args_list
        self.assertIs(first.args[0],second.args[0])
        self.assertEqual(first.kwargs['beam_size'],3);self.assertEqual(second.kwargs['beam_size'],5)
        self.assertEqual(self.engine.memory.messages()[-2]['content'],'Jaka jest temperatura w gabinecie?')
        self.assertTrue(self.report()['stt_retry_used'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
