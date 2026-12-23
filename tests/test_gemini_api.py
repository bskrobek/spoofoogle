"""Synthetic Gemini adapter checks: no cloud traffic or home actions."""
import json, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import httpx

import ai_account_usage as account_usage
import ai_backend_settings as settings
import api_model_catalog as catalog
import api_provider_errors as provider_errors
import gemini_api_backend as api
import installation_wizard as wizard
from test_openai_api import call, result, stats, tool


def gemini_response(*calls, text='Four.', finish='STOP'):
    parts = []
    for item in calls:
        parts.append({'functionCall': {'name': item.name, 'args': json.loads(item.arguments)}})
    if text:
        parts.append({'text': text})
    return {'candidates': [{'content': {'role': 'model', 'parts': parts}, 'finishReason': finish}],
            'usageMetadata': {'promptTokenCount': 12, 'candidatesTokenCount': 5, 'cachedContentTokenCount': 2}}


class GeminiSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'app'; self.root.mkdir()
        env = patch.dict(os.environ, {}, clear=True); env.start(); self.addCleanup(env.stop)
        connection = patch.object(settings, 'mcp_connection', side_effect=ValueError); connection.start(); self.addCleanup(connection.stop)
        self.key = 'AIza' + 'synthetic-gemini-key-0123456789'

    def save(self, **changes):
        return settings.save(self.root, {'expected_revision': settings.public_state(self.root)['revision'], **changes})

    def test_gemini_key_settings_and_connection_check_are_isolated(self):
        def checked(root, options, key, connection):
            return {'ok': True, 'fingerprint': settings._fingerprint([options['model'], key, connection or {}]), 'checked_at': 1}
        with patch.object(api, 'check_connection', side_effect=checked):
            state = self.save(backend='gemini', api_key=self.key, model='gemini-2.5-flash')
        self.assertEqual(state['backend'], 'gemini')
        self.assertEqual(state['model'], 'gemini-2.5-flash')
        self.assertFalse(state['web_search'])
        self.assertTrue(state['connection_check']['ok'])
        self.assertTrue(state['providers']['gemini']['api_key_configured'])
        self.assertNotIn(self.key, json.dumps(state))
        self.assertEqual(settings.credentials(self.root, 'gemini'), self.key)
        self.assertTrue(wizard.ai_ready(self.root, ai=state))
        state = settings.delete_key(self.root, {'provider': 'gemini', 'expected_revision': state['revision']})
        self.assertEqual(state['backend'], 'gemini')
        self.assertFalse(state['api_key_configured'])
        self.assertFalse(wizard.ai_ready(self.root, ai=state))

    def test_gemini_rejects_bad_keys_models_and_other_provider_keys(self):
        with self.assertRaises(ValueError):
            self.save(backend='gemini', api_key='sk-synthetic-openai-key-12345')
        with self.assertRaises(ValueError):
            self.save(backend='gemini', api_key=self.key, model='gpt-6.2-sol')
        with self.assertRaises(ValueError):
            self.save(backend='gemini', model='gemini-2.5-flash')
        self.assertEqual(settings.config(self.root)['backend'], 'codex')

    def test_gemini_catalog_uses_google_endpoint_and_filters_models(self):
        catalog._models_cache.clear()
        response = httpx.Response(200, json={
            'models': [
                {'name': 'models/gemini-2.5-flash', 'supportedGenerationMethods': ['generateContent']},
                {'name': 'models/gemini-2.5-flash-image', 'supportedGenerationMethods': ['generateContent']},
                {'name': 'models/text-embedding-004', 'supportedGenerationMethods': ['embedContent']},
            ]})
        client = NS(get=AsyncMock(return_value=response))
        manager = AsyncMock(); manager.__aenter__.return_value = client
        with patch('httpx.AsyncClient', return_value=manager) as factory:
            value = catalog.available_models(self.root, key=self.key, provider='gemini')
        self.assertEqual(value['models'], ['gemini-2.5-flash'])
        self.assertEqual(factory.call_args.kwargs['base_url'], 'https://generativelanguage.googleapis.com/v1beta')
        self.assertEqual(factory.call_args.kwargs['headers']['x-goog-api-key'], self.key)
        self.assertNotIn(self.key, factory.call_args.kwargs['base_url'])

    def test_gemini_check_uses_model_resource_and_provider_name(self):
        client = NS(get=AsyncMock(return_value=httpx.Response(200, json={'name': 'models/gemini-2.5-flash'})))
        manager = AsyncMock(); manager.__aenter__.return_value = client
        with patch('httpx.AsyncClient', return_value=manager), patch.object(api, 'optional_mcp_connection', return_value=None):
            value = api.check_connection(self.root, options={'backend': 'gemini', 'model': 'gemini-2.5-flash'}, key=self.key)
        self.assertTrue(value['ok']); self.assertEqual(value['provider'], 'gemini')
        client.get.assert_awaited_once_with('/models/gemini-2.5-flash')

    def test_gemini_routing_preserves_history_and_local_ha_priority(self):
        import speech_pipeline
        (self.root / 'assistant_backend.json').write_text('{"backend":"gemini"}')
        history = [{'role': 'user', 'content': 'Q'}, {'role': 'assistant', 'content': 'A'}]
        with patch.object(speech_pipeline, 'ROOT', self.root), patch('mini_timers.handle', return_value=None), \
                patch('ha_local_assist.handle', return_value=None), patch.object(api, 'answer', return_value='Four.') as remote:
            self.assertEqual(speech_pipeline.answer('Two plus two?', history=history), 'Four.')
            remote.assert_called_once_with('Two plus two?', history=history)
        with patch.object(speech_pipeline, 'ROOT', self.root), patch('mini_timers.handle', return_value=None), \
                patch('ha_local_assist.handle', return_value='Done.'), patch.object(api, 'answer') as remote:
            self.assertEqual(speech_pipeline.answer('Turn on the light'), 'Done.')
            remote.assert_not_called()

    def test_gemini_provider_errors_and_account_usage(self):
        error = api.GeminiAPIError(403, {'error': {'status': 'PERMISSION_DENIED', 'message': 'bad key'}})
        self.assertEqual(provider_errors.classify(error, 'gemini')['error_code'], 'authentication')
        self.assertIn('Gemini', provider_errors.message(error, 'gemini', language='en'))
        usage = account_usage.snapshot(self.root, 'gemini')
        self.assertEqual(usage['provider'], 'gemini')
        self.assertEqual(usage['status'], 'unsupported')

    def test_thinking_config_mapping(self):
        self.assertEqual(api.thinking_config({'model': 'gemini-3.5-flash-lite'}, {'reasoning_effort': 'low'}), {'thinkingLevel': 'minimal'})
        self.assertEqual(api.thinking_config({'model': 'gemini-3.5-flash'}, {'reasoning_effort': 'high'}), {'thinkingLevel': 'medium'})
        self.assertEqual(api.thinking_config({'model': 'gemini-2.5-flash'}, {'reasoning_effort': 'medium'}), {'thinkingBudget': 1024})
        self.assertEqual(api.thinking_config({'model': 'gemini-2.5-pro'}, {'reasoning_effort': 'low'}), {'thinkingBudget': 128})
        self.assertIsNone(api.thinking_config({'model': 'gemma-3-27b-it'}, {'reasoning_effort': 'low'}))


class GeminiLoopTests(unittest.IsolatedAsyncioTestCase):
    async def run_agent(self, responses, tools=None, session=None, preferences=None):
        requests = []
        queue = list(responses)
        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json=queue.pop(0))
        client = httpx.AsyncClient(base_url=api.BASE, transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(client.aclose)
        session = session or NS(call_tool=AsyncMock(return_value=result()))
        counts = stats()
        text = await api.run_turn(client, session, tools or [tool()], {'backend': 'gemini', 'model': 'gemini-2.5-flash', 'web_search': False},
                                  'Synthetic instructions', [{'role': 'user', 'content': 'Synthetic question'}],
                                  preferences or {'reasoning_effort': 'low'}, counts)
        return text, requests, session, counts

    async def test_general_answer_works_and_sanitizes_schema(self):
        text, requests, session, counts = await self.run_agent([gemini_response(text='Two plus two is four.')])
        self.assertEqual(text, 'Two plus two is four.')
        session.call_tool.assert_not_awaited()
        self.assertEqual(counts['api_requests'], 1); self.assertEqual(counts['input_tokens'], 12)
        first = requests[0]
        self.assertEqual(first['systemInstruction']['parts'][0]['text'], 'Synthetic instructions')
        declaration = first['tools'][0]['functionDeclarations'][0]
        self.assertEqual(declaration['name'], 'ha_get_state')
        schema = declaration['parameters']
        self.assertEqual(schema['properties']['entity_id']['type'], 'string')
        self.assertNotIn('additionalProperties', json.dumps(schema))
        self.assertEqual(first['generationConfig']['thinkingConfig'], {'thinkingBudget': 0})

    async def test_model_tool_call_executes_locally_and_returns_function_response(self):
        text, requests, session, counts = await self.run_agent([gemini_response(call()), gemini_response(text='The light is on.', finish='STOP')])
        session.call_tool.assert_awaited_once_with('ha_get_state', {'entity_id': 'light.synthetic'})
        self.assertEqual(text, 'The light is on.'); self.assertEqual(counts['api_requests'], 2)
        second = requests[1]
        self.assertEqual(second['contents'][-1]['role'], 'user')
        function_response = second['contents'][-1]['parts'][0]['functionResponse']
        self.assertEqual(function_response['name'], 'ha_get_state')
        self.assertEqual(function_response['response']['state'], 'on')

    async def test_duplicate_write_is_not_executed_twice(self):
        command = tool('ha_call_service', read_only=False)
        _, requests, session, _ = await self.run_agent([
            gemini_response(call('ha_call_service'), call('ha_call_service'), text=''),
            gemini_response(call('ha_call_service'), call('ha_call_service'), text=''),
            gemini_response(text='Done.')], tools=[command])
        self.assertEqual(session.call_tool.await_count, 1)
        self.assertEqual(len(requests[-1]['contents'][-1]['parts']), 2)

    async def test_discovery_enables_additional_tool_without_executing_discovery(self):
        extra = tool('ha_get_todo')
        responses = [gemini_response(call('ha_discover_tools', {'query': 'ha_get_todo'}), text=''),
                     gemini_response(call('ha_get_todo'), text=''),
                     gemini_response(text='Done.')]
        _, requests, session, _ = await self.run_agent(responses, tools=[tool(), extra])
        session.call_tool.assert_awaited_once_with('ha_get_todo', {'entity_id': 'light.synthetic'})
        first_names = [item['name'] for item in requests[0]['tools'][0]['functionDeclarations']]
        second_names = [item['name'] for item in requests[1]['tools'][0]['functionDeclarations']]
        self.assertNotIn('ha_get_todo', first_names); self.assertIn('ha_get_todo', second_names)

    async def test_tool_timeout_is_not_retried(self):
        session = NS(call_tool=AsyncMock(side_effect=TimeoutError('synthetic')))
        with self.assertRaises(TimeoutError):
            await self.run_agent([gemini_response(call('ha_call_service'), text='')], tools=[tool('ha_call_service', False)], session=session)
        session.call_tool.assert_awaited_once()

    async def test_read_error_retries_only_before_action_started(self):
        attempts = []
        class FlakyClient:
            def __init__(self, fail_second=False): self.fail_second = fail_second
            async def post(self, path, json):
                attempts.append(path)
                if len(attempts) == 1:
                    raise httpx.ReadError('stale keepalive')
                return httpx.Response(200, json=gemini_response(text='Recovered.'))
        counts = stats()
        text = await api.run_turn(FlakyClient(), None, [], {'model': 'gemini-2.5-flash'}, '', [{'role': 'user', 'content': 'Hi'}], {'reasoning_effort': 'low'}, counts)
        self.assertEqual(text, 'Recovered.')
        self.assertEqual(len(attempts), 2)

        attempts.clear()
        counts = stats()
        counts['action_started'] = True
        with self.assertRaises(httpx.ReadError):
            await api.run_turn(FlakyClient(), None, [], {'model': 'gemini-2.5-flash'}, '', [{'role': 'user', 'content': 'Hi'}], {'reasoning_effort': 'low'}, counts)
        self.assertEqual(len(attempts), 1)

    async def test_recoverable_mcp_errors_return_to_model_while_write_errors_fail(self):
        read_fail = NS(isError=True, structuredContent={'success': False, 'error': 'not_found'}, content=[])
        session = NS(call_tool=AsyncMock(return_value=read_fail))
        text, _, _, _ = await self.run_agent([gemini_response(call('ha_get_state'), text=''), gemini_response(text='Not found.')],
                                             tools=[tool('ha_get_state', read_only=True)], session=session)
        self.assertEqual(text, 'Not found.')

        write_fail = NS(isError=True, structuredContent={'success': False, 'error': 'INTERNAL'}, content=[])
        session = NS(call_tool=AsyncMock(return_value=write_fail))
        with self.assertRaises(RuntimeError):
            await self.run_agent([gemini_response(call('ha_call_service'), text='')],
                                 tools=[tool('ha_call_service', read_only=False)], session=session)

    async def test_http_error_is_classified_without_retry(self):
        class FailingClient:
            def __init__(self, requests): self.requests = requests
            async def post(self, path, json):
                self.requests.append(json)
                return httpx.Response(429, json={'error': {'status': 'RESOURCE_EXHAUSTED', 'message': 'quota'}})
        requests = []
        counts = stats()
        with self.assertRaises(api.GeminiAPIError) as caught:
            await api.run_turn(FailingClient(requests), None, [], {'model': 'gemini-2.5-flash'}, '', [], {'reasoning_effort': 'low'}, counts)
        self.assertEqual(caught.exception.status_code, 429); self.assertEqual(caught.exception.code, 'rate_limit_exceeded')
        self.assertEqual(len(requests), 1)

    async def test_large_model_schema_is_normalized(self):
        schema = api.clean_schema({'type': 'object', 'additionalProperties': False, 'properties': {
            'value': {'anyOf': [{'type': 'string'}, {'type': 'null'}]},
            'items': {'type': 'array', 'items': {'type': ['integer', 'null']}},
            'nested': {'type': 'object', 'properties': {'flag': {'type': 'boolean', 'default': False}}}}})
        self.assertNotIn('additionalProperties', json.dumps(schema))
        self.assertEqual(schema['properties']['value'], {'type': 'string', 'nullable': True})
        self.assertEqual(schema['properties']['items']['items'], {'type': 'integer', 'nullable': True})
        self.assertNotIn('default', schema['properties']['nested']['properties']['flag'])


if __name__ == '__main__':
    unittest.main()
