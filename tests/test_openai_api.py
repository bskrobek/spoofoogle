"""Synthetic API/MCP calls. No cloud requests or device actions."""
import copy,json,os,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,Mock,patch
import ai_backend_settings as settings
import openai_api_backend as api

def tool(name='ha_get_state',read_only=True):
 return NS(name=name,description='Synthetic tool',inputSchema={'type':'object','properties':{'entity_id':{'type':'string'}},'required':['entity_id'],'additionalProperties':False},annotations=NS(readOnlyHint=read_only))
def call(name='ha_get_state',args=None):
 return NS(type='function_call',name=name,arguments=json.dumps(args or {'entity_id':'light.synthetic'}),call_id=name+str(time.time_ns()))
def response(*calls,text='Gotowe.'):
 return NS(output=list(calls),output_text=text,status='completed',usage=NS(input_tokens=10,output_tokens=5,input_tokens_details=NS(cached_tokens=2)))
def result(success=True):return NS(isError=not success,structuredContent={'success':success,'state':'on'},content=[])
def stats():return {'api_requests':0,'tool_calls':0,'input_tokens':0,'output_tokens':0,'cached_input_tokens':0,'mcp_seconds':0.0,'tools':[],'action_started':False}

class AgentLoopTests(unittest.IsolatedAsyncioTestCase):
 async def run_agent(self,responses,tools=None,session=None):
  client=NS(responses=NS(create=AsyncMock(side_effect=responses)))
  session=session or NS(call_tool=AsyncMock(return_value=result()))
  counts=stats()
  text=await api.run_turn(client,session,tools or [tool()],{'model':'gpt-6.2-sol','web_search':False},'Synthetic instructions',[{'role':'user','content':'Synthetic question'}],{'reasoning_effort':'low'},counts)
  return text,client,session,counts
 async def test_general_answer_works_without_a_mcp_session_or_discovery_tools(self):
  client=NS(responses=NS(create=AsyncMock(return_value=response(text='Four.'))))
  text=await api.run_turn(client,None,[],{'model':'gpt-6.2-sol','web_search':False},'Synthetic instructions',[{'role':'user','content':'Two plus two?'}],{'reasoning_effort':'low'},stats())
  self.assertEqual(text,'Four.');self.assertEqual(client.responses.create.call_args.kwargs['tools'],[])
 async def test_general_answer_does_not_call_mcp_or_keep_remote_history(self):
  text,client,session,counts=await self.run_agent([response(text='Cztery.')])
  self.assertEqual(text,'Cztery.');session.call_tool.assert_not_awaited()
  request=client.responses.create.call_args.kwargs
  self.assertFalse(request['store']);self.assertFalse(request['parallel_tool_calls'])
  self.assertNotIn('previous_response_id',request)
  self.assertEqual(counts['api_requests'],1);self.assertEqual(counts['input_tokens'],10)
 async def test_model_tool_call_is_executed_locally_and_result_returned(self):
  text,client,session,counts=await self.run_agent([response(call()),response(text='Światło jest włączone.')])
  session.call_tool.assert_awaited_once_with('ha_get_state',{'entity_id':'light.synthetic'})
  self.assertEqual(counts['api_requests'],2)
  self.assertEqual(text,'Światło jest włączone.')
  messages=client.responses.create.call_args.kwargs['input']
  self.assertTrue(any(isinstance(m,dict) and m.get('type')=='function_call_output' and 'on' in m['output'] for m in messages))
 async def test_duplicate_write_is_not_executed_twice(self):
  command=tool('ha_call_service',read_only=False)
  _,_,session,_=await self.run_agent([response(call('ha_call_service')),response(call('ha_call_service')),response()],tools=[command])
  self.assertEqual(session.call_tool.await_count,1)
 async def test_timeout_after_dispatch_does_not_retry_or_call_another_model(self):
  session=NS(call_tool=AsyncMock(side_effect=TimeoutError('synthetic')))
  client=NS(responses=NS(create=AsyncMock(return_value=response(call('ha_call_service')))))
  with self.assertRaises(TimeoutError):await api.run_turn(client,session,[tool('ha_call_service',False)],{'model':'test','web_search':False},'',[],{'reasoning_effort':'low'},stats())
  session.call_tool.assert_awaited_once();client.responses.create.assert_awaited_once()
 async def test_error_result_never_executes_second_requested_action(self):
  session=NS(call_tool=AsyncMock(return_value=result(False)))
  with self.assertRaises(RuntimeError):await self.run_agent([response(call('ha_call_service'),call('ha_call_service'))],tools=[tool('ha_call_service',False)],session=session)
  session.call_tool.assert_awaited_once()
 async def test_unknown_tool_cannot_be_called(self):
  session=NS(call_tool=AsyncMock())
  with self.assertRaises(ValueError):await self.run_agent([response(call('ha_restart'))],session=session)
  session.call_tool.assert_not_awaited()
 async def test_discovery_enables_additional_tool_without_executing_discovery(self):
  extra=tool('ha_get_todo')
  responses=[response(call('ha_discover_tools',{'query':'ha_get_todo'})),response(call('ha_get_todo')),response()]
  _,client,session,_=await self.run_agent(responses,tools=[tool(),extra])
  session.call_tool.assert_awaited_once_with('ha_get_todo',{'entity_id':'light.synthetic'})
  first=client.responses.create.call_args_list[0].kwargs['tools'];second=client.responses.create.call_args_list[1].kwargs['tools']
  self.assertNotIn('ha_get_todo',[t['name'] for t in first]);self.assertIn('ha_get_todo',[t['name'] for t in second])

class BackendConfigurationTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)/'app';self.root.mkdir()
  self.environment=patch.dict(os.environ,{},clear=True);self.environment.start();self.addCleanup(self.environment.stop)
  self.connection=patch.object(settings,'mcp_connection',return_value={'url':'http://127.0.0.1/private-synthetic-mcp','headers':{'Authorization':'Bearer synthetic-mcp-token'},'source':'test'})
  self.connection.start();self.addCleanup(self.connection.stop)
 def save(self,**changes):return settings.save(self.root,{'expected_revision':settings.public_state(self.root)['revision'],**changes})
 def test_openai_can_be_saved_without_home_assistant(self):
  with patch.object(settings,'mcp_connection',side_effect=ValueError),patch('openai_api_backend.check_connection',return_value={'ok':True}) as check:
   value=self.save(backend='openai',api_key='sk-synthetic-openai-no-ha-12345',model='gpt-6.2-sol')
  self.assertEqual(value['backend'],'openai');self.assertFalse(value['mcp_configured']);self.assertIsNone(check.call_args.kwargs['connection'])
 def test_key_and_mcp_secrets_never_appear_in_public_settings(self):
  key='sk-synthetic-openai-secret-123456'
  value=self.save(backend='codex',api_key=key,model='gpt-6.2-sol',web_search=True)
  raw=json.dumps(value)
  for private in (key,'private-synthetic-mcp','synthetic-mcp-token'):self.assertNotIn(private,raw)
  self.assertTrue(value['api_key_configured']);self.assertEqual(value['backend'],'codex')
  self.assertNotIn(key,(self.root/'assistant_backend.json').read_text())
  if os.name!='nt':self.assertEqual(settings.secret_path(self.root).stat().st_mode&0o777,0o600)
 def test_stale_save_does_not_overwrite_new_configuration(self):
  old=settings.public_state(self.root)['revision'];self.save(backend='codex',model='gpt-6.1-sol')
  with self.assertRaises(ValueError):settings.save(self.root,{'expected_revision':old,'model':'different-model'})
 def test_missing_key_cannot_activate_api(self):
  with self.assertRaises(ValueError):self.save(backend='openai')
  self.assertEqual(settings.config(self.root)['backend'],'codex')
 def test_api_activation_checks_connection_before_persisting_selection(self):
  self.save(backend='codex',api_key='sk-synthetic-secret-123456789')
  with patch('openai_api_backend.check_connection',side_effect=ValueError('Synthetic failure')):
   with self.assertRaises(ValueError):self.save(backend='openai')
  self.assertEqual(settings.config(self.root)['backend'],'codex')
  with patch('openai_api_backend.check_connection',return_value={'ok':True,'model':'test'}) as check:
   self.assertEqual(self.save(backend='openai')['backend'],'openai');check.assert_called_once()
 def test_existing_worker_uses_shared_config_and_credentials(self):
  self.save(backend='codex',api_key='sk-synthetic-secret-123456789')
  worker=self.root.parent/'runtime/device_agents/0123456789abcdef/app';worker.mkdir(parents=True)
  (worker/'assistant_backend.json').symlink_to(self.root/'assistant_backend.json')
  self.assertEqual(settings.credentials(worker),settings.credentials(self.root))
  self.assertEqual(settings.secret_path(worker),settings.secret_path(self.root))

class ContextTests(unittest.TestCase):
 def test_house_room_and_own_history_are_loaded_fresh(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);(root/'voice_agent').mkdir()
   (root/'voice_agent/AGENTS.md').write_text('Synthetic system rules')
   (root/'agent_context.json').write_text(json.dumps({'shared':'House facts','speaker':'Office facts'}))
   (root/'voice_device.json').write_text(json.dumps({'name':'Office 2','room':'gabinet'}))
   history=[{'role':'user','content':'Previous own question'},{'role':'assistant','content':'Previous own answer'}]
   with patch('ha_entity_catalog.refresh_in_background'),patch('ha_entity_catalog.prefetch_states',return_value=None),patch('ha_entity_catalog.context',return_value={}):
    instructions,messages,_=api.prompt(root,'Jaka jest tutaj temperatura?',history)
    self.assertIn('Synthetic system rules',instructions)
    payload=json.loads(messages[-1]['content'])
    self.assertEqual(payload['configured_context'],{'shared':'House facts','speaker':'Office facts'})
    self.assertEqual(payload['current_voice_device']['room'],'gabinet')
    self.assertEqual(messages[:2],history)
    (root/'agent_context.json').write_text(json.dumps({'shared':'Updated house facts','speaker':'Office facts'}))
    _,fresh,_=api.prompt(root,'Nowe pytanie',[])
    self.assertIn('Updated house facts',fresh[-1]['content']);self.assertEqual(len(fresh),1)
 def test_incomplete_or_wrong_role_history_is_rejected(self):
  for history in ([{'role':'user','content':'alone'}],[{'role':'system','content':'x'},{'role':'assistant','content':'y'}]):
   with self.assertRaises(ValueError):api.history_messages(history)

class RoutingTests(unittest.TestCase):
 def test_local_ha_success_never_calls_api(self):
  import speech_pipeline
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);(root/'assistant_backend.json').write_text('{"backend":"openai"}')
   with patch.object(speech_pipeline,'ROOT',root),patch('mini_timers.handle',return_value=None),patch('ha_local_assist.handle',return_value='Gotowe.'),patch('openai_api_backend.answer') as remote:
    self.assertEqual(speech_pipeline.answer('Włącz światło'),'Gotowe.');remote.assert_not_called()
 def test_api_selection_preserves_question_and_own_history(self):
  import speech_pipeline
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);(root/'assistant_backend.json').write_text('{"backend":"openai"}')
   history=[{'role':'user','content':'Q'},{'role':'assistant','content':'A'}]
   with patch.object(speech_pipeline,'ROOT',root),patch('mini_timers.handle',return_value=None),patch('ha_local_assist.handle',return_value=None),patch('openai_api_backend.answer',return_value='Odpowiedź API') as remote,patch('codex_backend.answer') as cli:
    self.assertEqual(speech_pipeline.answer('Pytanie',history=history),'Odpowiedź API')
    remote.assert_called_once_with('Pytanie',history=history);cli.assert_not_called()

if __name__=='__main__':unittest.main()
