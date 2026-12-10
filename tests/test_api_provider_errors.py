"""Billing errors are distinct from request limits, without secrets or action replay."""
import asyncio,json,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,Mock,patch
import httpx,openai
import api_provider_errors as errors
import ai_backend_settings as settings
import openai_api_backend as backend

def failure(status,code,kind=None):
 return openai.APIStatusError('Synthetic private message',response=httpx.Response(status,request=httpx.Request('POST','https://api.openai.com/v1/responses')),body={'code':code,'type':kind,'message':'synthetic-private-data'})

class ProviderErrorTests(unittest.TestCase):
 def test_specific_code_wins_over_insufficient_quota_type(self):
  self.assertEqual(errors.classify(failure(429,'credit_balance_exhausted','insufficient_quota'))['error_code'],'insufficient_balance')
  self.assertEqual(errors.classify(failure(429,'project_spend_limit_exceeded','insufficient_quota'))['error_code'],'spend_limit')
  self.assertEqual(errors.classify(failure(429,'insufficient_quota'))['error_code'],'billing_quota')
  self.assertEqual(errors.classify(failure(429,'rate_limit_exceeded'))['error_code'],'rate_limited')
 def test_deepseek_402_is_balance_and_429_is_request_limit(self):
  self.assertEqual(errors.classify(failure(402,None),'deepseek')['error_code'],'insufficient_balance')
  self.assertEqual(errors.classify(failure(429,None),'deepseek')['error_code'],'rate_limited')
 def test_other_errors_and_unknown_fields_are_safe(self):
  for status,expected in [(401,'authentication'),(404,'model_unavailable'),(503,'api_unavailable')]:self.assertEqual(errors.classify(failure(status,None))['error_code'],expected)
  value=errors.classify(failure(400,'synthetic-private-code','synthetic-private-type'))
  self.assertNotIn('private',json.dumps(value));self.assertEqual(value['error_code'],'api_error')
 def test_voice_messages_and_action_uncertainty_are_distinct(self):
  error=failure(429,'credit_balance_exhausted','insufficient_quota')
  self.assertIn('Brak środków',errors.message(error));self.assertIn('no available credit',errors.message(error,language='en'))
  self.assertIn('DeepSeek',errors.message(failure(402,None),'deepseek'))
  self.assertIn('Sprawdź stan urządzenia',errors.message(error,action_started=True))
  self.assertNotIn('Doładuj',errors.message(error,action_started=True))
 def test_public_status_is_key_scoped_cleared_on_success_and_contains_no_raw_data(self):
  with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{},clear=True):
   root=Path(directory)/'app';root.mkdir();key='sk-synthetic-billing-key-123456'
   settings._write(settings.secret_path(root),{'api_key':key},private=True)
   details=errors.classify(failure(429,'credit_balance_exhausted','insufficient_quota'));errors.record(root,'openai',details,expected_key=key)
   state=settings.public_state(root);self.assertEqual(state['providers']['openai']['last_error']['error_code'],'insufficient_balance')
   self.assertNotIn(key,json.dumps(state));self.assertNotIn('synthetic-private',json.dumps(state))
   errors.record(root,'openai',expected_key=key);self.assertIsNone(errors.last_error(root,'openai'))
   settings._write(settings.secret_path(root),{'api_key':'sk-synthetic-replacement-key-123456'},private=True)
   errors.record(root,'openai',details,expected_key=key);self.assertIsNone(errors.last_error(root,'openai'))
 def test_failed_answer_records_exact_code_and_never_uses_another_provider(self):
  with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{},clear=True):
   root=Path(directory)/'app';root.mkdir();key='sk-synthetic-billing-key-123456'
   settings._write(settings.secret_path(root),{'api_key':key},private=True)
   (root/'assistant_backend.json').write_text('{"backend":"openai"}')
   engine=NS(key=key,ask=Mock(side_effect=failure(429,'credit_balance_exhausted','insufficient_quota')))
   with patch.object(backend,'ROOT',root),patch.object(backend,'prompt',return_value=('',[],{})),patch.object(backend,'runtime',return_value=engine),patch('codex_backend.answer') as cli:
    answer=backend.answer('Synthetic question')
   engine.ask.assert_called_once();cli.assert_not_called();self.assertIn('Brak środków',answer)
   row=json.loads((root.parent/'logs/codex_turns.jsonl').read_text().splitlines()[-1]);self.assertEqual(row['error_code'],'insufficient_balance');self.assertEqual(row['http_status'],429);self.assertEqual(row['provider_error_code'],'credit_balance_exhausted');self.assertFalse(row['success']);self.assertNotIn('Synthetic question',json.dumps(row))
 def test_privacy_discards_unrecognized_error_details(self):
  from privacy import metric
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory)/'app';root.mkdir()
   metric(root,'codex',{'error_code':'synthetic-private','provider_error_code':'synthetic-private','http_status':'private','message':'private'})
   row=(root.parent/'logs/codex_turns.jsonl').read_text();self.assertNotIn('private',row)

class ProviderHTTPErrorTests(unittest.IsolatedAsyncioTestCase):
 async def test_real_sdk_reports_credit_error_without_retries(self):
  count=0
  def serve(request):
   nonlocal count;count+=1
   return httpx.Response(429,json={'error':{'message':'Synthetic message','type':'insufficient_quota','code':'credit_balance_exhausted'}})
  async with openai.AsyncOpenAI(api_key='sk-synthetic-credit-key-123456',max_retries=0,http_client=httpx.AsyncClient(transport=httpx.MockTransport(serve))) as client:
   with self.assertRaises(openai.RateLimitError) as caught:await client.responses.create(model='synthetic-model',input='Synthetic')
  self.assertEqual(errors.classify(caught.exception)['error_code'],'insufficient_balance');self.assertEqual(count,1)

if __name__=='__main__':unittest.main()
