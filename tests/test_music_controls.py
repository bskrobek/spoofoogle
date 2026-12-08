import unittest
from unittest.mock import Mock,patch
from music_intents import control_request
import local_music

class ControlIntentTests(unittest.TestCase):
    def test_spaces_do_not_change_fixed_intents(self):
        for text in ('Zatrzymaj odtwarzanie.','Zatrzymaj od twarzanie.','Zatrzymajodtwarzanie','z a t r z y m a j muzykę'):
            self.assertEqual(control_request(text,'pl'),'stop',text)
    def test_preserve_bare_stop_and_other_devices(self):
        for text in ('STOP','Zatrzymaj timer','Zatrzymaj odtwarzanie w gabinecie','Nie zatrzymuj muzyki','Zatrzymaj muzykę i włącz światło'):
            self.assertIsNone(control_request(text,'pl'),text)
    def test_pause_and_languages(self):
        self.assertEqual(control_request('Wstrzymaj odtwarzanie','pl'),'pause')
        self.assertEqual(control_request('Pause playback','en'),'pause')
        self.assertEqual(control_request('Stop music on this speaker','en'),'stop')
        self.assertEqual(control_request('Stoppe die Wiedergabe','de'),'stop')
        self.assertIsNone(control_request('Zatrzymaj muzykę','en'))

class ControlExecutionTests(unittest.TestCase):
    def execute(self,results,text='Zatrzymaj od twarzanie.'):
        client=Mock()
        with patch.object(local_music,'device',return_value={'music_assistant_entity_id':'media_player.source'}),patch.object(local_music,'Client',return_value=client),patch.object(local_music,'unpack',side_effect=results),patch.object(local_music,'metric'),patch.object(local_music,'transcript_diagnostic'):
            response=local_music.handle(text,'unused')
        return response,client
    def test_stop_dispatches_only_once_to_source(self):
        response,client=self.execute([{}, {'state':'playing'},{'success':True},{'state':'idle'}])
        calls=[c.args[1]['arguments'] for c in client.rpc.call_args_list if c.args[1].get('name')=='ha_call_service']
        self.assertEqual(len(calls),1);self.assertEqual(calls[0]['service'],'media_stop');self.assertEqual(calls[0]['entity_id'],'media_player.source')
        self.assertEqual(response,'Zatrzymałam odtwarzanie.')
    def test_pause_is_distinct(self):
        response,client=self.execute([{}, {'state':'playing'},{},{'state':'paused'}],'Wstrzymaj muzykę')
        calls=[c.args[1]['arguments'] for c in client.rpc.call_args_list if c.args[1].get('name')=='ha_call_service']
        self.assertEqual(calls[0]['service'],'media_pause');self.assertIn('Wstrzymałam',response)
    def test_already_stopped_has_no_write(self):
        response,client=self.execute([{}, {'state':'idle'}])
        self.assertIn('już',response)
        self.assertFalse(any(c.args[1].get('name')=='ha_call_service' for c in client.rpc.call_args_list))
    def test_uncertain_write_never_returns_fallback(self):
        response,client=self.execute([{}, {'state':'playing'},TimeoutError()])
        self.assertIsInstance(response,str);self.assertIn('Nie mogę potwierdzić',response)
    def test_successful_request_is_not_proof_of_stopping(self):
        response,client=self.execute([{}, {'state':'playing'},{},{'state':'playing'}])
        self.assertIn('nie potwierdził',response)
    def test_pipeline_bypasses_second_stt_and_ai(self):
        import speech_pipeline
        retry=Mock()
        with patch.object(local_music,'handle',return_value='Zatrzymałam odtwarzanie.'),patch('ha_local_assist.handle',side_effect=AssertionError('Should not reach HA conversation')),patch('codex_backend.answer',side_effect=AssertionError('Should not reach AI')):
            self.assertEqual(speech_pipeline.answer('Zatrzymaj od twarzanie.',retry_transcription=retry),'Zatrzymałam odtwarzanie.')
        retry.assert_not_called()
