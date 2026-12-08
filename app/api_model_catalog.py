"""Read-only, credential-scoped model catalog for the authenticated dashboard."""
import asyncio,hashlib,logging,threading,time
from ai_backend_settings import credentials

_models_lock=threading.Lock()
_models_cache={}

def available_models(root,key=None):
 key=key or credentials(root)
 if not isinstance(key,str) or not key.startswith('sk-') or len(key)<20 or len(key)>2048 or any(ord(c)<33 for c in key):raise ValueError('Podaj poprawny klucz OpenAI API.')
 identity=hashlib.sha256(key.encode()).hexdigest()
 with _models_lock:
  cached=_models_cache.get(identity)
  if cached and time.monotonic()-cached[0]<300:return {'models':cached[1]}
 async def fetch():
  from openai import AsyncOpenAI
  import httpx
  for name in ('httpx','httpcore'):logging.getLogger(name).setLevel(logging.CRITICAL)
  async with AsyncOpenAI(api_key=key,max_retries=0,timeout=10,http_client=httpx.AsyncClient(trust_env=False)) as client:
   page=await client.models.list();names={item.id for item in page.data}
  excluded=('audio','realtime','transcrib','tts','image','search','deep-research','-pro','chat-latest')
  choices=sorted(name for name in names if name.startswith(('gpt-5','gpt-6','o3','o4')) and not any(word in name for word in excluded))
  return choices
 try:names=asyncio.run(fetch())
 except Exception as error:
  if type(error).__name__=='AuthenticationError':raise ValueError('Klucz OpenAI API został odrzucony.') from None
  raise ValueError('Nie udało się pobrać listy modeli OpenAI API.') from None
 with _models_lock:
  _models_cache.clear();_models_cache[identity]=(time.monotonic(),names)
 return {'models':names}
