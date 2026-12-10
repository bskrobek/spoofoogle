"""Read-only, credential-scoped model catalog for the authenticated dashboard."""
import asyncio,hashlib,logging,threading,time
from ai_backend_settings import credentials,config,api_provider

_models_lock=threading.Lock()
_models_cache={}

def available_models(root,key=None,provider=None):
 provider=provider or api_provider(config(root)['backend'])
 if provider not in ('openai','deepseek'):raise ValueError('Nieprawidłowy dostawca API.')
 key=key or credentials(root,provider)
 if not isinstance(key,str) or not key.startswith('sk-') or len(key)<20 or len(key)>2048 or any(ord(c)<33 for c in key):raise ValueError('Podaj poprawny klucz API wybranego dostawcy.')
 identity=hashlib.sha256((provider+'|'+key).encode()).hexdigest()
 with _models_lock:
  cached=_models_cache.get(identity)
  if cached and time.monotonic()-cached[0]<300:return {'models':cached[1]}
 async def fetch():
  from openai import AsyncOpenAI
  import httpx
  for name in ('httpx','httpcore'):logging.getLogger(name).setLevel(logging.CRITICAL)
  async with AsyncOpenAI(api_key=key,**({'base_url':'https://api.deepseek.com'} if provider=='deepseek' else {}),max_retries=0,timeout=10,http_client=httpx.AsyncClient(trust_env=False)) as client:
   page=await client.models.list();names={item.id for item in page.data}
  if provider=='deepseek':return sorted(name for name in names if name.startswith('deepseek-') and len(name)<=100)
  excluded=('audio','realtime','transcrib','tts','image','search','deep-research','-pro','chat-latest')
  choices=sorted(name for name in names if name.startswith(('gpt-5','gpt-6','o3','o4')) and not any(word in name for word in excluded))
  return choices
 try:names=asyncio.run(fetch())
 except Exception as error:
  from api_provider_errors import classify,message,record
  if key==credentials(root,provider):record(root,provider,classify(error,provider),expected_key=key)
  if classify(error,provider)['error_code']!='api_error':raise ValueError(message(error,provider)) from None
  if type(error).__name__=='AuthenticationError':raise ValueError('Klucz API wybranego dostawcy został odrzucony.') from None
  raise ValueError('Nie udało się pobrać listy modeli wybranego dostawcy API.') from None
 with _models_lock:
  _models_cache.clear();_models_cache[identity]=(time.monotonic(),names)
 return {'models':names}
