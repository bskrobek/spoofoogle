"""Real SDKs over loopback HTTP; synthetic OpenAI/MCP services only."""
import asyncio,json,tempfile,threading,time,unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch
from openai import AsyncOpenAI as OriginalClient
from openai_api_backend import Runtime

def counts():return {'api_requests':0,'tool_calls':0,'input_tokens':0,'output_tokens':0,'cached_input_tokens':0,'mcp_seconds':0.0,'tools':[],'action_started':False}

class LocalSDKIntegrationTests(unittest.TestCase):
 def test_cancelled_transport_does_not_leave_request_waiting(self):
  async def broken(worker):
   worker.loop=asyncio.get_running_loop();worker.requests=asyncio.Queue();worker.ready.set()
   await worker.requests.get();raise asyncio.CancelledError()
  with patch.object(Runtime,'_serve',broken):
   runtime=Runtime('sk-synthetic',{'url':'http://127.0.0.1/mcp','headers':{}})
   started=time.monotonic()
   with self.assertRaises(RuntimeError):runtime.ask({},'',[],{},counts())
   runtime.close();self.assertLess(time.monotonic()-started,3)
   self.assertFalse(runtime.thread.is_alive())
 def test_close_during_startup_does_not_leave_background_thread(self):
  runtime=Runtime('sk-synthetic',{'url':'http://127.0.0.1:9/mcp','headers':{}})
  runtime.close();self.assertFalse(runtime.thread.is_alive())
 def test_persistent_mcp_and_stateless_openai_round_trips(self):
  requests=[];rpc_methods=[]
  class Handler(BaseHTTPRequestHandler):
   def log_message(self,*args):pass
   def reply(self,status,data):
    raw=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   def do_GET(self):self.reply(405,{})
   def do_DELETE(self):self.reply(200,{})
   def do_POST(self):
    data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
    if self.path=='/mcp':
     method=data['method'];rpc_methods.append(method)
     if method.startswith('notifications/'):
      self.send_response(202);self.send_header('Content-Length','0');self.end_headers();return
     if method=='initialize':result={'protocolVersion':'2025-11-25','capabilities':{'tools':{}},'serverInfo':{'name':'synthetic','version':'1'}}
     elif method=='tools/list':result={'tools':[{'name':'ha_get_state','description':'Synthetic state read','inputSchema':{'type':'object','properties':{'entity_id':{'type':'string'}},'required':['entity_id']},'annotations':{'readOnlyHint':True}}]}
     elif method=='tools/call':result={'content':[{'type':'text','text':'{"success":true,"state":"on"}'}],'isError':False}
     else:raise AssertionError(method)
     return self.reply(200,{'jsonrpc':'2.0','id':data['id'],'result':result})
    if self.path!='/v1/responses':return self.reply(404,{})
    requests.append(data)
    got_result=any(item.get('type')=='function_call_output' for item in data['input'])
    output=[{'id':'msg_synthetic','type':'message','role':'assistant','status':'completed','content':[{'type':'output_text','text':'Światło jest włączone.','annotations':[]}]}] if got_result else [{'id':'fc_synthetic','type':'function_call','call_id':'call_synthetic','name':'ha_get_state','arguments':'{"entity_id":"light.synthetic"}','status':'completed'}]
    self.reply(200,{'id':'resp_synthetic','object':'response','created_at':int(time.time()),'status':'completed','model':'synthetic-model','output':output,'usage':{'input_tokens':10,'output_tokens':5,'total_tokens':15,'input_tokens_details':{'cached_tokens':0},'output_tokens_details':{'reasoning_tokens':0}}})
  server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
  thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
  address='http://127.0.0.1:'+str(server.server_port)
  def client(**kwargs):return OriginalClient(base_url=address+'/v1',**kwargs)
  runtime=None
  try:
   with patch('openai.AsyncOpenAI',side_effect=client):
    runtime=Runtime('sk-synthetic-no-cloud',{'url':address+'/mcp','headers':{},'source':'fixture'})
    for question in ('First isolated question','Second isolated question'):
     stats=counts()
     answer=runtime.ask({'model':'synthetic-model','web_search':False},'Synthetic instructions',[{'role':'user','content':question}],{'reasoning_effort':'low'},stats)
     self.assertEqual(answer,'Światło jest włączone.');self.assertEqual(stats['api_requests'],2)
    runtime.close()
   self.assertEqual(rpc_methods.count('initialize'),1)
   self.assertEqual(rpc_methods.count('tools/list'),1)
   self.assertEqual(rpc_methods.count('tools/call'),2)
   self.assertEqual(len(requests),4)
   self.assertEqual(requests[0]['input'],[{'role':'user','content':'First isolated question'}])
   self.assertEqual(requests[2]['input'],[{'role':'user','content':'Second isolated question'}])
   self.assertTrue(all(request['store'] is False for request in requests))
   self.assertFalse(runtime.thread.is_alive())
  finally:
   if runtime and runtime.thread.is_alive():runtime.close()
   server.shutdown();server.server_close();thread.join(timeout=3)

if __name__=='__main__':unittest.main()
