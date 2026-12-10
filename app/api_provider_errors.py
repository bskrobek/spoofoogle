"""Provider errors reduced to safe categories; no raw messages or credentials retained."""
import hashlib,json,logging,time

BALANCE={'credit_balance_exhausted','insufficient_balance'}
SPEND={'billing_hard_limit_reached','organization_spend_limit_exceeded','project_spend_limit_exceeded','api_key_spend_limit_exceeded'}
QUOTA={'insufficient_quota','organization_usage_limit_exceeded'}
RATE={'rate_limit_exceeded','rate_limit_error','slow_down'}
PROVIDER_CODES=BALANCE|SPEND|QUOTA|RATE|{'invalid_api_key','model_not_found','server_is_overloaded'}
CODES={'insufficient_balance','spend_limit','billing_quota','rate_limited','authentication','model_unavailable','timeout','api_unavailable','api_error'}

class ResponseFailure(RuntimeError):
 def __init__(self,code):self.code=code;super().__init__('Provider response failed')

def classify(error,provider='openai'):
 body=getattr(error,'body',None)
 if isinstance(body,dict) and isinstance(body.get('error'),dict):body=body['error']
 if not isinstance(body,dict):body={}
 raw=getattr(error,'code',None) or body.get('code');kind=getattr(error,'type',None) or body.get('type')
 raw=raw if isinstance(raw,str) and raw in PROVIDER_CODES else None
 kind=kind if isinstance(kind,str) and kind in PROVIDER_CODES else None
 status=getattr(error,'status_code',None)
 if status is None:status=getattr(getattr(error,'response',None),'status_code',None)
 status=status if type(status) is int and 100<=status<=599 else None
 name=type(error).__name__
 if raw in BALANCE or provider=='deepseek' and status==402:code='insufficient_balance'
 elif raw in SPEND:code='spend_limit'
 elif raw in QUOTA or kind in QUOTA:code='billing_quota'
 elif raw in RATE or status==429 or name=='RateLimitError':code='rate_limited'
 elif raw=='invalid_api_key' or status==401 or name=='AuthenticationError':code='authentication'
 elif raw=='model_not_found' or status==404:code='model_unavailable'
 elif name in ('APITimeoutError','TimeoutError','ReadTimeout','ConnectTimeout'):code='timeout'
 elif status is not None and status>=500:code='api_unavailable'
 else:code='api_error'
 return {'error_code':code,**({'http_status':status} if status else {}),**({'provider_error_code':raw} if raw else {})}

MESSAGES={
 'insufficient_balance':('Brak środków na koncie {provider} API. Doładuj konto w panelu dostawcy.','The {provider} API account has no available credit. Add credit in the provider billing dashboard.'),
 'spend_limit':('Osiągnięto limit wydatków {provider} API. Sprawdź limity rozliczeń.','The {provider} API spending limit has been reached. Check the billing limits.'),
 'billing_quota':('Brak środków lub wyczerpany limit rozliczeń {provider} API. Sprawdź saldo i limity.','The {provider} API credit or billing quota is exhausted. Check credit and billing limits.'),
 'rate_limited':('{provider} API chwilowo ogranicza liczbę zapytań. Spróbuj ponownie później.','{provider} API is temporarily limiting requests. Please try again later.'),
 'authentication':('Klucz {provider} API został odrzucony. Sprawdź ustawienia asystenta.','{provider} rejected the API key. Check the assistant settings.'),
 'model_unavailable':('Wybrany model {provider} API nie jest dostępny dla tego klucza.','The selected {provider} API model is unavailable for this key.'),
 'timeout':('Przekroczono czas oczekiwania na API lub Home Assistant. Spróbuj ponownie później.','The API or Home Assistant timed out. Please try again later.'),
 'api_unavailable':('{provider} API jest chwilowo niedostępne. Spróbuj ponownie później.','{provider} API is temporarily unavailable. Please try again later.'),
 'api_error':('Nie udało mi się uzyskać odpowiedzi z API lub Home Assistanta. Spróbuj ponownie za chwilę.','I could not get a response from the API or Home Assistant. Please try again shortly.')}

def message(error,provider='openai',language='pl',action_started=False):
 if action_started:return 'Nie udało mi się potwierdzić wykonania polecenia w Home Assistant. Sprawdź stan urządzenia przed ponowieniem.' if language=='pl' else 'I could not confirm the Home Assistant action. Check the device state before trying again.'
 return MESSAGES[classify(error,provider)['error_code']][0 if language=='pl' else 1].format(provider='DeepSeek' if provider=='deepseek' else 'OpenAI')

def _identity(root,provider):
 from ai_backend_settings import credentials
 return hashlib.sha256((provider+'|'+credentials(root,provider)).encode()).hexdigest()

def _path(root,provider):
 from ai_backend_settings import shared_root
 return shared_root(root).parent/('runtime/'+provider+'_last_api_error.json')

def record(root,provider,details=None,expected_key=None):
 if provider not in ('openai','deepseek'):return
 try:
  from ai_backend_settings import shared_root,_write,credentials
  from speaker_settings import config_lock
  safe={key:details[key] for key in ('error_code','http_status','provider_error_code') if key in details} if details else None
  with config_lock(shared_root(root)):
   if expected_key is not None and credentials(root,provider)!=expected_key:return
   _write(_path(root,provider),{'fingerprint':_identity(root,provider),'checked_at':time.time(),'error':safe})
 except (OSError,ValueError,TypeError):logging.warning('[api-status] status could not be saved; details omitted')

def last_error(root,provider):
 from ai_backend_settings import _read
 value=_read(_path(root,provider),{})
 if value.get('fingerprint')!=_identity(root,provider):return None
 error=value.get('error')
 if not isinstance(error,dict) or error.get('error_code') not in CODES:return None
 return {key:error[key] for key in ('error_code','http_status','provider_error_code') if key in error}|{'checked_at':value.get('checked_at')}
