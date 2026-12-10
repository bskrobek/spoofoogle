"""Synthetic DeepSeek adapter checks: no cloud traffic or home actions."""
import json,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
import ai_backend_settings as settings
import api_model_catalog as catalog
import openai_api_backend as api
from test_openai_api import call,response,result,stats,tool

class DeepSeekSettingsTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  env=patch.dict(os.environ,{},clear=True);env.start();self.addCleanup(env.stop)
  connection=patch.object(settings,'mcp_connection',side_effect=ValueError);connection.start();self.addCleanup(connection.stop)
 def save(self,**changes):return settings.save(self.root,{'expected_revision':settings.public_state(self.root)['revision'],**changes})
 def test_provider_keys_models_and_checks_are_isolated(self):
  first='sk-synthetic-openai-key-123456';second='sk-synthetic-deepseek-key-123456'
  def checked(root,options,key,connection):
   return {'ok':True,'fingerprint':settings._fingerprint([options['model'],key,connection or {}]),'checked_at':1}
  with patch.object(api,'check_connection',side_effect=checked):
   self.save(backend='openai',api_key=first,model='gpt-6.2-sol')
   state=self.save(backend='deepseek',api_key=second,web_search=True)
   self.assertEqual(state['model'],'deepseek-flash');self.assertFalse(state['web_search']);self.assertTrue(state['connection_check']['ok'])
   self.assertTrue(state['providers']['openai']['connection_check']['ok'])
   self.assertEqual(settings.credentials(self.root,'openai'),first);self.assertEqual(settings.credentials(self.root,'deepseek'),second)
   self.assertNotIn(first,json.dumps(state));self.assertNotIn(second,json.dumps(state))
   state=self.save(backend='openai');self.assertEqual(state['model'],'gpt-6.2-sol')
   # Compatibility payload; the current UI uses delete_key without a backend switch.
   self.save(backend='codex',api_provider='deepseek',clear_api_key=True)
  self.assertEqual(settings.credentials(self.root,'deepseek'),'');self.assertEqual(settings.credentials(self.root,'openai'),first)
 def test_openai_key_cannot_activate_deepseek_and_failed_check_preserves_selection(self):
  self.save(backend='codex',api_key='sk-synthetic-openai-key-123456')
  with patch.object(api,'check_connection') as check:
   with self.assertRaises(ValueError):self.save(backend='deepseek')
   check.assert_not_called()
  with patch.object(api,'check_connection',side_effect=ValueError('Synthetic failure')):
   with self.assertRaises(ValueError):self.save(backend='deepseek',api_key='sk-synthetic-deepseek-key-123456')
  self.assertEqual(settings.config(self.root)['backend'],'codex');self.assertEqual(settings.credentials(self.root,'deepseek'),'')
 def test_delete_saved_key_preserves_active_backend_model_and_other_provider(self):
  with patch.object(api,'check_connection',return_value={'ok':True}):
   self.save(backend='openai',api_key='sk-synthetic-openai-key-123456')
   self.save(backend='deepseek',api_key='sk-synthetic-deepseek-key-123456')
  before=(self.root/'assistant_backend.json').read_bytes()
  state=settings.public_state(self.root);self.assertTrue(state['providers']['deepseek']['api_key_saved'])
  result=settings.delete_key(self.root,{'provider':'deepseek','expected_revision':state['revision']})
  self.assertEqual(result['backend'],'deepseek');self.assertEqual((self.root/'assistant_backend.json').read_bytes(),before)
  self.assertFalse(result['api_key_configured']);self.assertFalse(result['providers']['deepseek']['api_key_saved']);self.assertFalse(result['connection_check']['ok'])
  self.assertTrue(result['providers']['openai']['api_key_saved'])
 def test_delete_is_revision_checked_and_environment_key_is_not_saved(self):
  self.save(backend='codex',api_key='sk-synthetic-openai-key-123456')
  state=settings.public_state(self.root)
  with self.assertRaises(ValueError):settings.delete_key(self.root,{'provider':'openai','expected_revision':'stale'})
  self.assertTrue(settings.public_state(self.root)['providers']['openai']['api_key_saved'])
  with patch.dict(os.environ,{'DEEPSEEK_API_KEY':'sk-synthetic-env-key-123456'}):
   state=settings.public_state(self.root);self.assertTrue(state['providers']['deepseek']['api_key_configured']);self.assertFalse(state['providers']['deepseek']['api_key_saved'])
   with self.assertRaises(ValueError):settings.delete_key(self.root,{'provider':'deepseek','expected_revision':state['revision']})
 def test_shared_codex_model_is_saved_with_connection_and_used_by_speakers(self):
  from agent_preferences import selected_model
  state=self.save(backend='codex',cli_model='synthetic-shared-model')
  self.assertEqual(state['cli_model'],'synthetic-shared-model')
  speaker=self.root.parent/'speaker';speaker.mkdir();(speaker/'assistant_backend.json').symlink_to(self.root/'assistant_backend.json')
  (speaker/'agent_preferences.json').write_text('{"cli_model":"synthetic-old-speaker-model"}')
  self.assertEqual(selected_model(speaker),'synthetic-shared-model')
  with patch.object(api,'check_connection',return_value={'ok':True}):self.save(backend='deepseek',api_key='sk-synthetic-deepseek-key-123456')
  self.assertEqual(settings.public_state(self.root)['cli_model'],'synthetic-shared-model')
 def test_model_save_keeps_legacy_until_explicit_save_and_rejects_wrong_provider(self):
  from agent_preferences import selected_model
  (self.root/'agent_preferences.json').write_text('{"cli_model":"synthetic-legacy-model"}')
  self.assertEqual(settings.public_state(self.root)['cli_model'],'synthetic-legacy-model');self.assertEqual(selected_model(self.root),'synthetic-legacy-model')
  self.save(backend='codex',cli_model='synthetic-new-model');self.assertEqual(selected_model(self.root),'synthetic-new-model')
  for changes in ({'backend':'deepseek','cli_model':'synthetic-model'},{'backend':'codex','cli_model':'invalid model'}):
   with self.assertRaises(ValueError):self.save(**changes)
 def test_wrong_provider_and_invalid_model_are_rejected(self):
  for changes in ({'backend':'deepseek','api_provider':'openai'},{'backend':'deepseek','model':'gpt-6.2-sol'},{'api_provider':{} }):
   with self.subTest(changes=changes),self.assertRaises(ValueError):self.save(**changes)
 def test_deepseek_catalog_uses_own_endpoint_and_does_not_store_draft(self):
  catalog._models_cache.clear();client=NS(models=NS(list=AsyncMock(return_value=NS(data=[NS(id='deepseek-flash'),NS(id='deepseek-v4-pro'),NS(id='gpt-6.2-sol')]))))
  manager=AsyncMock();manager.__aenter__.return_value=client
  with patch('openai.AsyncOpenAI',return_value=manager) as factory:
   value=catalog.available_models(self.root,key='sk-synthetic-deepseek-key-123456',provider='deepseek')
  self.assertEqual(value['models'],['deepseek-flash','deepseek-v4-pro']);self.assertEqual(factory.call_args.kwargs['base_url'],'https://api.deepseek.com')
  self.assertFalse(settings.secret_path(self.root).exists())
 def test_deepseek_check_uses_model_list_not_retrieve(self):
  client=NS(models=NS(list=AsyncMock(return_value=NS(data=[NS(id='deepseek-flash')])),retrieve=AsyncMock()))
  manager=AsyncMock();manager.__aenter__.return_value=client
  with patch('openai.AsyncOpenAI',return_value=manager),patch.object(api,'optional_mcp_connection',return_value=None):
   value=api.check_connection(self.root,options={'backend':'deepseek','model':'deepseek-flash'},key='sk-synthetic-deepseek-key-123456')
  self.assertTrue(value['ok']);self.assertEqual(value['provider'],'deepseek');client.models.retrieve.assert_not_awaited()
 def test_deepseek_routing_preserves_history_and_local_ha_priority(self):
  import speech_pipeline
  (self.root/'assistant_backend.json').write_text('{"backend":"deepseek"}')
  history=[{'role':'user','content':'Q'},{'role':'assistant','content':'A'}]
  with patch.object(speech_pipeline,'ROOT',self.root),patch('mini_timers.handle',return_value=None),patch('ha_local_assist.handle',return_value=None),patch.object(api,'answer',return_value='Four.') as remote:
   self.assertEqual(speech_pipeline.answer('Two plus two?',history=history),'Four.')
   remote.assert_called_once_with('Two plus two?',history=history,backend='deepseek')
  with patch.object(speech_pipeline,'ROOT',self.root),patch('mini_timers.handle',return_value=None),patch('ha_local_assist.handle',return_value='Done.'),patch.object(api,'answer') as remote:
   self.assertEqual(speech_pipeline.answer('Turn on the light'),'Done.');remote.assert_not_called()

class DeepSeekLoopTests(unittest.IsolatedAsyncioTestCase):
 async def test_effort_mapping_and_provider_specific_payload(self):
  for effort,expected in [('low','none'),('medium','low'),('high','high')]:
   client=NS(responses=NS(create=AsyncMock(return_value=response(text='Four.'))))
   value=await api.run_turn(client,None,[],{'backend':'deepseek','model':'deepseek-flash','web_search':True},'',[],{'reasoning_effort':effort},stats())
   self.assertEqual(value,'Four.');request=client.responses.create.call_args.kwargs
   self.assertEqual(request['reasoning'],{'effort':expected});self.assertEqual(request['tools'],[])
   for field in ('include','store','parallel_tool_calls','previous_response_id'):self.assertNotIn(field,request)
 async def test_parallel_duplicate_writes_run_once_and_reasoning_is_replayed(self):
  reasoning=NS(type='reasoning',content=[{'type':'reasoning_text','text':'Synthetic reasoning'}])
  client=NS(responses=NS(create=AsyncMock(side_effect=[response(reasoning,call('ha_call_service'),call('ha_call_service')),response(text='Done.')])) )
  session=NS(call_tool=AsyncMock(return_value=result()))
  await api.run_turn(client,session,[tool('ha_call_service',False)],{'backend':'deepseek','model':'deepseek-flash','web_search':False},'',[],{'reasoning_effort':'low'},stats())
  session.call_tool.assert_awaited_once();messages=client.responses.create.call_args.kwargs['input'];self.assertIn(reasoning,messages)
  self.assertEqual(sum(isinstance(item,dict) and item.get('type')=='function_call_output' for item in messages),2)
 async def test_dispatch_timeout_never_retries_or_changes_provider(self):
  client=NS(responses=NS(create=AsyncMock(return_value=response(call('ha_call_service')))))
  session=NS(call_tool=AsyncMock(side_effect=TimeoutError('synthetic')))
  with self.assertRaises(TimeoutError):await api.run_turn(client,session,[tool('ha_call_service',False)],{'backend':'deepseek','model':'deepseek-flash','web_search':False},'',[],{'reasoning_effort':'low'},stats())
  session.call_tool.assert_awaited_once();client.responses.create.assert_awaited_once()

if __name__=='__main__':unittest.main()
