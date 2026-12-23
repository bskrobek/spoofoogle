"""Read-only, credential-scoped model catalog for the authenticated dashboard."""
import asyncio,hashlib,logging,re,threading,time
from ai_backend_settings import credentials,config,api_provider

_models_lock=threading.Lock()
_models_cache={}

def _record(item):
 if isinstance(item,dict):return item
 if callable(getattr(item,'model_dump',None)):return item.model_dump()
 return getattr(item,'__dict__',{})
def _candidate(item):
 import re
 data=_record(item)
 if not isinstance(data,dict):return None
 name=data.get('id')
 if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}',name):return None
 inputs=data.get('input_modalities');outputs=data.get('output_modalities')
 if isinstance(inputs,list) and 'text' not in inputs or isinstance(outputs,list) and 'text' not in outputs:return None
 confirmed=isinstance(inputs,list) and 'text' in inputs and isinstance(outputs,list) and 'text' in outputs
 # Exclude known non-text tasks, not particular model generations or price tiers.
 blocked=r'(?:^|[-_:])(?:whisper|tts|audio|realtime|transcribe|transcription|embedding|embeddings|moderation|image|dall|sora|search|deep-research)(?:[-_:]|$)'
 if not confirmed and re.search(blocked,name,re.I):return None
 return name

def available_models(root,key=None,provider=None):
 provider=provider or api_provider(config(root)['backend'])
 if provider not in ('openai','deepseek','gemini'):raise ValueError('Nieprawidłowy dostawca API.')
 key=key or credentials(root,provider)
 if not isinstance(key,str) or len(key)>2048 or any(ord(c)<33 for c in key):raise ValueError('Podaj poprawny klucz API wybranego dostawcy.')
 if provider=='gemini':
  if not re.fullmatch(r'(?:AIza|AQ\.)[0-9A-Za-z_.-]{20,2000}',key):raise ValueError('Podaj poprawny klucz API wybranego dostawcy.')
 elif not key.startswith('sk-') or len(key)<20:raise ValueError('Podaj poprawny klucz API wybranego dostawcy.')
 identity=hashlib.sha256((provider+'|'+key).encode()).hexdigest()
 with _models_lock:
  cached=_models_cache.get(identity)
  if cached and time.monotonic()-cached[0]<300:return {'models':cached[1]}
 async def fetch():
  import httpx
  if provider=='gemini':
   from gemini_api_backend import _decode
   for name in ('httpx','httpcore'):logging.getLogger(name).setLevel(logging.CRITICAL)
   async with httpx.AsyncClient(base_url='https://generativelanguage.googleapis.com/v1beta',headers={'x-goog-api-key':key},trust_env=False,timeout=10) as client:
    names=set();token=None;pages=0
    while True:
     pages+=1
     if pages>20:raise ValueError('Model catalog exceeds pagination limit')
     params={'pageSize':1000}
     if token:params['pageToken']=token
     body=_decode(await client.get('/models',params=params))
     for item in body.get('models',[]):
      if not isinstance(item,dict):continue
      methods=item.get('supportedGenerationMethods')
      if not isinstance(methods,list) or 'generateContent' not in methods:continue
      raw=item.get('name','')
      name=_candidate({'id':raw.split('/',1)[-1] if isinstance(raw,str) else ''})
      if name and name.startswith(('gemini-','gemma-')):names.add(name)
     token=body.get('nextPageToken')
     if not token:break
   return sorted(names)
  from openai import AsyncOpenAI
  for name in ('httpx','httpcore'):logging.getLogger(name).setLevel(logging.CRITICAL)
  async with AsyncOpenAI(api_key=key,**({'base_url':'https://api.deepseek.com'} if provider=='deepseek' else {}),max_retries=0,timeout=10,http_client=httpx.AsyncClient(trust_env=False)) as client:
   page=await client.models.list();names=set();pages=0
   while True:
    pages+=1
    if pages>20:raise ValueError('Model catalog exceeds pagination limit')
    for item in page.data:
     name=_candidate(item)
     if name and (provider!='deepseek' or name.startswith('deepseek-')):names.add(name)
    if not callable(getattr(page,'has_next_page',None)) or not page.has_next_page():break
    page=await page.get_next_page()
  return sorted(names)

 try:names=asyncio.run(fetch())
 except Exception as error:
  from api_provider_errors import classify,message,record
  if key==credentials(root,provider):record(root,provider,classify(error,provider),expected_key=key)
  if classify(error,provider)['error_code']!='api_error':raise ValueError(message(error,provider)) from None
  if type(error).__name__=='AuthenticationError':raise ValueError('Klucz API wybranego dostawcy został odrzucony.') from None
  raise ValueError('Nie udało się pobrać listy modeli wybranego dostawcy API.') from None
 with _models_lock:
  expired=[key for key,(checked,_) in _models_cache.items() if time.monotonic()-checked>=300]
  for key in expired:_models_cache.pop(key,None)
  if len(_models_cache)>=32:_models_cache.pop(min(_models_cache,key=lambda key:_models_cache[key][0]))
  _models_cache[identity]=(time.monotonic(),names)
 return {'models':names}
