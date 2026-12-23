import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ha_local_assist as local


def reply(kind='query_answer', text='Temperatura wynosi 22 stopnie.', code=None, failed=None, success=None):
    details={'success':success or [],'failed':failed or []}
    if code:details['code']=code
    return {'structuredContent':{'success':True,'result':{'response':{
        'response_type':kind,'speech':{'plain':{'speech':text}},'data':details},
        'conversation_id':'synthetic-session'}}}


class FakeClient:
    def __init__(self,result=None):
        self.result=result or reply()
        self.calls=[]

    def rpc(self,method,params):
        self.calls.append((method,params))
        if params['name']=='ha_get_skill_guide':return {'structuredContent':{'success':True,'content':'synthetic guide'}}
        if params['arguments'].get('ws_command')=='conversation/prepare':return {'structuredContent':{'success':True}}
        if isinstance(self.result,Exception):raise self.result
        return self.result

    def commands(self):
        return [p['arguments']['data'] for m,p in self.calls
            if p['name']=='ha_call_service' and p['arguments'].get('ws_command')=='conversation/process']


class NativeAssistTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)
        self.policy={'enabled':True,'language':'pl','agent_id':'conversation.home_assistant','device_id':'a'*32}
        self.save()
        self.client=FakeClient()
        self.router=local.Router()
        replacement=patch.object(local,'Client',return_value=self.client)
        self.constructor=replacement.start();self.addCleanup(replacement.stop)

    def save(self):
        (self.root/'ha_local_assist.json').write_text(json.dumps(self.policy),encoding='utf-8')

    def handle(self,text='Jaka jest temperatura?',history=None):
        return self.router.handle(text,history=history,root=self.root)

    def test_calls_native_agent_with_exact_unicode_and_device_not_default_ai(self):
        q='Czy światło w łazience jest włączone?'
        self.assertEqual(self.handle(q),'Temperatura wynosi 22 stopnie.')
        self.assertEqual(self.client.commands(),[{'text':q,'language':'pl',
            'agent_id':'conversation.home_assistant','device_id':'a'*32}])
        self.assertEqual(self.client.calls[0][1]['name'],'ha_get_skill_guide')

    def test_no_match_or_no_targets_falls_through(self):
        for code in ('no_intent_match','no_valid_targets'):
            self.client.result=reply('error',code=code)
            self.assertIsNone(self.handle())
            self.assertIsNone(self.router.conversation_id)

    def test_execution_error_unknown_code_and_partial_success_never_fall_through(self):
        for code in ('failed_to_handle','unknown','future-new-code'):
            self.client.result=reply('error','Błąd wykonania.',code=code)
            self.assertEqual(self.handle(),'Błąd wykonania.')
        self.client.result=reply('error','Częściowy błąd.',code='no_valid_targets',success=[{'id':'light.one'}])
        self.assertEqual(self.handle(),'Częściowy błąd.')

    def test_action_done_without_speech_is_still_handled(self):
        self.client.result=reply('action_done','')
        self.assertIn('Wykonano',self.handle())

    def test_partial_action_is_not_reported_as_full_success(self):
        self.client.result=reply('action_done','',failed=[{'id':'light.one'}])
        self.assertIn('nie wykonał całego',self.handle())

    def test_timeout_after_dispatch_does_not_retry_or_fallback(self):
        self.client.result=TimeoutError('private request must not be logged')
        self.assertIn('Nie mogę potwierdzić',self.handle())
        self.assertEqual(len(self.client.commands()),1)

    def test_tool_error_and_malformed_response_do_not_fallback(self):
        for response in ({'isError':True},{'structuredContent':{'success':False}},
             {'structuredContent':{'success':True}},reply('unrecognized-new-type')):
            self.client.result=response
            self.assertIn('Nie mogę potwierdzić',self.handle())

    def test_failure_before_dispatch_keeps_existing_llm_path(self):
        with patch.object(local,'Client',side_effect=ConnectionError('private endpoint')):
            self.assertIsNone(self.handle())
        self.assertFalse(self.client.commands())

    def test_disabled_missing_or_empty_input_does_not_connect(self):
        self.policy['enabled']=False;self.save()
        self.assertIsNone(self.handle())
        self.assertIsNone(self.handle(''))
        (self.root/'ha_local_assist.json').unlink()
        self.assertIsNone(self.handle())
        self.constructor.assert_not_called()

    def test_configuration_cannot_select_an_llm_agent(self):
        for invalid in ('conversation.openai_conversation',None,'homeassistant'):
            self.policy['agent_id']=invalid;self.save()
            self.assertIn('Nie mogę potwierdzić',self.handle())
        self.assertFalse(self.client.commands())

    def test_bad_language_or_device_cannot_change_dispatch_shape(self):
        for key,value in [('language','pl;other'),('device_id','../../private')]:
            self.policy={'enabled':True,'language':'pl','device_id':'a'*32}
            self.policy[key]=value;self.save()
            self.assertIn('Nie mogę potwierdzić',self.handle())
        self.assertFalse(self.client.commands())

    def test_context_reused_only_with_recent_local_history(self):
        self.handle()
        history=[{'role':'user','content':'poprzednie'},{'role':'assistant','content':'odpowiedź'}]
        self.handle('a w kuchni?',history)
        self.assertEqual(self.client.commands()[-1]['conversation_id'],'synthetic-session')
        self.router.last_local-=301
        self.handle('a w kuchni?',history)
        self.assertNotIn('conversation_id',self.client.commands()[-1])
        self.handle('Nowe pytanie',history=[])
        self.assertNotIn('conversation_id',self.client.commands()[-1])

    def test_fallback_clears_native_context(self):
        self.handle()
        self.client.result=reply('error',code='no_intent_match')
        self.assertIsNone(self.handle('Pytanie ogólne',history=[{},{}]))
        self.assertIsNone(self.router.conversation_id)

    def test_warm_loads_sentences_without_any_user_turn_or_action(self):
        self.router.warm(self.root)
        self.assertFalse(self.client.commands())
        self.assertEqual(self.client.calls[-1][1]['arguments'],{'ws_command':'conversation/prepare',
            'data':{'language':'pl','agent_id':'conversation.home_assistant'}})

    def test_metrics_do_not_save_question_answer_or_tool_arguments(self):
        self.handle('Prywatna wypowiedź')
        logged=(self.root/'logs/local_ha_turns.jsonl').read_text()
        self.assertNotIn('Prywatna',logged)
        self.assertNotIn('Temperatura',logged)
        self.assertNotIn('synthetic-session',logged)
        self.assertEqual(json.loads(logged)['route'],'handled')

    def test_pipeline_handled_success_and_uncertain_result_never_invoke_models(self):
        import speech_pipeline,codex_backend
        with patch.object(local,'_router',self.router),patch.object(speech_pipeline,'ROOT',self.root),patch.object(codex_backend,'answer',side_effect=AssertionError('must not run')),patch.object(speech_pipeline,'_deepseek_answer',side_effect=AssertionError('must not run')):
            self.assertEqual(speech_pipeline.answer('Jaka jest temperatura?'),'Temperatura wynosi 22 stopnie.')
            self.client.result=TimeoutError()
            self.assertIn('Nie mogę potwierdzić',speech_pipeline.answer('Wyłącz światło'))

    def test_pipeline_no_match_calls_existing_codex_once_with_history(self):
        import speech_pipeline,codex_backend
        (self.root/'assistant_backend.json').write_text('{"backend":"codex"}')
        self.client.result=reply('error',code='no_intent_match')
        history=[{'role':'user','content':'Poprzednie'},{'role':'assistant','content':'Odpowiedź'}]
        with patch.object(local,'_router',self.router),patch.object(speech_pipeline,'ROOT',self.root),patch.object(codex_backend,'answer',return_value='Odpowiedź AI') as model:
            self.assertEqual(speech_pipeline.answer('Dlaczego niebo jest niebieskie?',history),'Odpowiedź AI')
            model.assert_called_once_with('Dlaczego niebo jest niebieskie?',history=history)

    def test_room_diagnostics_are_only_counts_and_booleans(self):
        hints=local.diagnostic_hints('Wyłącz światła w gabinecie')
        self.assertTrue(hints['office_word_seen'])
        self.assertTrue(hints['light_word_seen'])
        self.assertEqual(hints['input_word_count'],4)
        self.assertTrue(all(type(v) in (bool,int) for v in hints.values()))
        self.assertFalse(local.diagnostic_hints('Prywatna wypowiedź')['office_word_seen'])

    def test_ssml_is_not_spoken_as_markup(self):
        self.assertEqual(local.speech({'speech':{'ssml':{'speech':'<speak>Gotowe &amp; OK</speak>'}}}),'Gotowe & OK')

    def test_retries_without_device_id_when_ha_schema_rejects_device_id(self):
        calls=[]
        def rpc(method,params):
            if params['name']=='ha_get_skill_guide':return {'structuredContent':{'success':True,'content':'guide'}}
            data=dict(params['arguments']['data'])
            calls.append(data)
            if 'device_id' in data:
                return {'isError':True,'content':[{'type':'text','text':"extra keys not allowed @ data['device_id']"}]}
            return reply('error',code='no_intent_match')
        self.client.rpc=rpc
        self.assertIsNone(self.handle('Pytanie ogólne'))
        self.assertEqual(len(calls),2)
        self.assertIn('device_id',calls[0])
        self.assertNotIn('device_id',calls[1])
        self.assertFalse(self.router.supports_device_id)
        self.assertIsNone(self.handle('Kolejne pytanie'))
        self.assertEqual(len(calls),3)
        self.assertNotIn('device_id',calls[2])


if __name__=='__main__':unittest.main()
