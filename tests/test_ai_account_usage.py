"""Read-only account metadata, provider isolation and protocol boundaries."""
import io,json,os,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import httpx
import ai_account_usage as usage

class AccountUsageTests(unittest.TestCase):
 def setUp(self):
  usage._cache.clear();self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def test_deepseek_reads_fixed_endpoint_and_only_returns_balance_fields(self):
  key='sk-synthetic-balance-key-123456'
  def serve(request):
   self.assertEqual(str(request.url),'https://api.deepseek.com/user/balance');self.assertEqual(request.headers['Authorization'],'Bearer '+key)
   return httpx.Response(200,json={'is_available':True,'balance_infos':[{'currency':'USD','total_balance':'12.50','granted_balance':'2.50','topped_up_balance':'10.00','secret':key}],'secret':key})
  real=httpx.Client
  with patch.object(usage,'credentials',return_value=key),patch('httpx.Client',side_effect=lambda **kwargs:real(transport=httpx.MockTransport(serve),**kwargs)):
   value=usage.snapshot(self.root,'deepseek')
  self.assertEqual(value['balances'][0]['total_balance'],'12.50');self.assertNotIn(key,json.dumps(value));self.assertNotIn('secret',json.dumps(value));self.assertEqual(value['status'],'ok')
 def test_cache_is_scoped_to_key_and_returned_data_is_a_copy(self):
  balance={'available':True,'balances':[{'total_balance':'1','currency':'USD'}]}
  with patch.object(usage,'credentials',return_value='synthetic-key-one') as key,patch.object(usage,'deepseek_balance',return_value=balance) as read:
   first=usage.snapshot(self.root,'deepseek');first['balances'][0]['total_balance']='edited'
   self.assertEqual(usage.snapshot(self.root,'deepseek')['balances'][0]['total_balance'],'1');self.assertEqual(read.call_count,1)
   key.return_value='synthetic-key-two';usage.snapshot(self.root,'deepseek');self.assertEqual(read.call_count,2)
 def test_missing_key_and_openai_never_call_remote_balance(self):
  with patch.object(usage,'credentials',return_value=''),patch.object(usage,'deepseek_balance') as read:
   self.assertEqual(usage.snapshot(self.root,'deepseek')['status'],'missing_key');self.assertEqual(usage.snapshot(self.root,'openai')['status'],'unsupported');read.assert_not_called()
 def test_failure_does_not_expose_exception_credentials_or_raw_server_response(self):
  with patch.object(usage,'credentials',return_value='synthetic-private'),patch.object(usage,'deepseek_balance',side_effect=RuntimeError('synthetic-private')):
   value=usage.snapshot(self.root,'deepseek')
  self.assertEqual(value['status'],'unavailable');self.assertNotIn('synthetic-private',json.dumps(value))
 def test_normalizes_actual_window_lengths_and_discards_account_details(self):
  value=usage.normalize_codex({'rateLimits':{'primary':{'usedPercent':15,'windowDurationMins':300,'resetsAt':1796860000},'secondary':{'usedPercent':40,'windowDurationMins':10080,'resetsAt':1796960000},'email':'private@example.invalid'}},{'dailyUsageBuckets':[{'startDate':'2026-12-10','tokens':1234},{'startDate':'bad','tokens':3}],'summary':{'private':'secret'}})
  self.assertEqual([x['window_minutes'] for x in value['windows']],[300,10080]);self.assertEqual(value['daily'],[{'date':'2026-12-10','tokens':1234}]);self.assertNotIn('private',json.dumps(value))
 def test_invalid_quota_and_nonfinite_balance_are_not_displayed(self):
  value=usage.normalize_codex({'rateLimits':{'primary':{'usedPercent':float('nan'),'windowDurationMins':300}}},{})
  self.assertEqual(value['windows'],[]);self.assertFalse(value['daily_available'])
  for number in ('NaN','Infinity','not-money'):
   with self.assertRaises(ValueError):usage._decimal(number)
 def test_codex_rpc_is_only_initialization_and_account_reads(self):
  result={'rateLimits':{'primary':{'usedPercent':20,'windowDurationMins':300,'resetsAt':1796860000}}}
  packets=[{'id':1,'result':{}},{'id':2,'result':result},{'id':3,'result':{'dailyUsageBuckets':[]}}]
  process=Mock(stdin=io.BytesIO(),stdout=io.BytesIO(b''.join((json.dumps(x)+'\n').encode() for x in packets)));process.poll.return_value=0
  sent=[];original_close=process.stdin.close;process.stdin.close=lambda:sent.append(process.stdin.getvalue())
  with patch('codex_backend.executable',return_value='codex'),patch('codex_auth.environment',return_value={}),patch.object(usage.subprocess,'Popen',return_value=process):value=usage.codex_usage()
  original_close();methods=[json.loads(line)['method'] for line in sent[0].splitlines()]
  self.assertEqual(methods,['initialize','initialized','account/rateLimits/read','account/usage/read']);self.assertEqual(value['windows'][0]['used_percent'],20)
 def test_invalid_provider_is_rejected(self):
  for provider in ('other',None,{},[]):
   with self.assertRaises(ValueError):usage.snapshot(self.root,provider)

if __name__=='__main__':unittest.main()
