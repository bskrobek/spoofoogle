import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,Mock,patch
import api_model_catalog as catalog
import openai_api_backend as backend

class ModelCatalogTests(unittest.TestCase):
 def setUp(self):
  catalog._models_cache.clear();self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def client(self,names):
  client=NS(models=NS(list=AsyncMock(return_value=NS(data=[NS(id=name) for name in names]))))
  manager=AsyncMock();manager.__aenter__.return_value=client
  return manager,client
 def test_lists_text_candidates_without_storing_draft_key(self):
  manager,client=self.client(['gpt-6.2-sol','gpt-5.4-mini','o3','whisper-1','gpt-5-realtime','gpt-5-pro'])
  with patch('openai.AsyncOpenAI',return_value=manager):
   result=catalog.available_models(self.root,key='sk-synthetic-draft-key-123456')
  self.assertEqual(result['models'],['gpt-5-pro','gpt-5.4-mini','gpt-6.2-sol','o3'])
  self.assertNotIn('sk-synthetic',json.dumps(result));self.assertFalse((self.root.parent/'runtime/openai_credentials.json').exists())
 def test_cache_is_scoped_to_api_key(self):
  first,_=self.client(['gpt-6.2-sol']);second,_=self.client(['gpt-5.4-mini'])
  with patch('openai.AsyncOpenAI',side_effect=[first,second]) as factory:
   one=catalog.available_models(self.root,key='sk-synthetic-first-key-123456')
   self.assertEqual(catalog.available_models(self.root,key='sk-synthetic-first-key-123456'),one)
   two=catalog.available_models(self.root,key='sk-synthetic-second-key-123456')
  self.assertNotEqual(one,two);self.assertEqual(factory.call_count,2)
 def test_invalid_key_is_rejected_without_network(self):
  with patch('openai.AsyncOpenAI') as factory:
   for key in ('bad','sk-invalid\nheader-1234567890',123):
    with self.assertRaises(ValueError):catalog.available_models(self.root,key=key)
  factory.assert_not_called()

 def test_future_generations_and_pro_tiers_are_not_hidden(self):
  manager,_=self.client(['nova-next','gpt-42-pro','o10','ft:nova:example','image-next','text-embedding-fast','whisper-1','sora-future'])
  (self.root/'assistant_backend.json').write_text('{"backend":"codex"}')
  before=(self.root/'assistant_backend.json').read_bytes()
  with patch('openai.AsyncOpenAI',return_value=manager):result=catalog.available_models(self.root,key='sk-synthetic-future-key-123456')
  self.assertEqual(result['models'],['ft:nova:example','gpt-42-pro','nova-next','o10'])
  self.assertEqual((self.root/'assistant_backend.json').read_bytes(),before)
 def test_provider_modalities_take_precedence_over_name_guesses(self):
  rows=[NS(id='vision-reader',input_modalities=['image'],output_modalities=['text']),NS(id='vector-next',input_modalities=['text'],output_modalities=['embedding']),NS(id='multimodal-image-reader',input_modalities=['text','image'],output_modalities=['text']),NS(id='unknown-text-candidate'),NS(id='invalid model')]
  manager=AsyncMock();manager.__aenter__.return_value=NS(models=NS(list=AsyncMock(return_value=NS(data=rows))))
  with patch('openai.AsyncOpenAI',return_value=manager):result=catalog.available_models(self.root,key='sk-synthetic-modalities-key-123456')
  self.assertEqual(result['models'],['multimodal-image-reader','unknown-text-candidate'])
 def test_paginated_catalogs_are_read_without_any_inference_request(self):
  second=NS(data=[NS(id='nova-second')],has_next_page=lambda:False)
  first=NS(data=[NS(id='nova-first')],has_next_page=lambda:True,get_next_page=AsyncMock(return_value=second))
  manager=AsyncMock();manager.__aenter__.return_value=NS(models=NS(list=AsyncMock(return_value=first)))
  with patch('openai.AsyncOpenAI',return_value=manager):result=catalog.available_models(self.root,key='sk-synthetic-pages-key-123456')
  self.assertEqual(result['models'],['nova-first','nova-second']);first.get_next_page.assert_awaited_once()
 def test_cache_survives_queries_for_another_account(self):
  first,_=self.client(['nova-one']);second,_=self.client(['nova-two'])
  with patch('openai.AsyncOpenAI',side_effect=[first,second]) as factory:
   one=catalog.available_models(self.root,key='sk-synthetic-one-key-123456')
   catalog.available_models(self.root,key='sk-synthetic-two-key-123456')
   self.assertEqual(catalog.available_models(self.root,key='sk-synthetic-one-key-123456'),one)
  self.assertEqual(factory.call_count,2)

class EffortTests(unittest.IsolatedAsyncioTestCase):
 async def test_selected_model_and_effort_are_sent_to_responses_api(self):
  response=NS(output=[],output_text='Cztery.',status='completed',usage=None)
  client=NS(responses=NS(create=AsyncMock(return_value=response)))
  session=NS(call_tool=AsyncMock())
  stats={'api_requests':0,'tool_calls':0,'input_tokens':0,'output_tokens':0,'cached_input_tokens':0,'mcp_seconds':0.0,'tools':[],'action_started':False}
  answer=await backend.run_turn(client,session,[],{'model':'gpt-6.1-sol','web_search':False},'Instructions',[],{'reasoning_effort':'high'},stats)
  self.assertEqual(answer,'Cztery.')
  self.assertEqual(client.responses.create.call_args.kwargs['model'],'gpt-6.1-sol')
  self.assertEqual(client.responses.create.call_args.kwargs['reasoning'],{'effort':'high'})
  session.call_tool.assert_not_awaited()

if __name__=='__main__':unittest.main()
