"""Shared AI provider configuration; credentials never appear in dashboard state."""
import hashlib,importlib.util,json,os,re,tomllib,uuid
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_MODEL='gpt-6.2-sol'

def shared_root(root):
 root=Path(root);path=root/'assistant_backend.json'
 return path.resolve().parent if path.exists() else root

def _read(path,default):
 try:return json.loads(Path(path).read_text(encoding='utf-8-sig'))
 except (OSError,ValueError):return default

def secret_path(root):return shared_root(root).parent/'runtime/openai_credentials.json'

def secret(root):
 value=_read(secret_path(root),{})
 return value if isinstance(value,dict) else {}

def credentials(root):return secret(root).get('api_key') or os.environ.get('OPENAI_API_KEY','')

def config(root):
 value=_read(shared_root(root)/'assistant_backend.json',{});options=value.get('openai',{})
 return {'backend':value.get('backend','codex'),'model':options.get('model',DEFAULT_MODEL),'web_search':options.get('web_search',True)}

def mcp_connection(root,secrets=None):
 value=secret(root) if secrets is None else secrets
 if value.get('mcp_url'):
  headers={'Authorization':'Bearer '+value['mcp_token']} if value.get('mcp_token') else {}
  return {'url':value['mcp_url'],'headers':headers,'source':'panel'}
 path=Path.home()/'.codex/config.toml'
 try:item=tomllib.loads(path.read_text(encoding='utf-8')).get('mcp_servers',{}).get('home-assistant',{})
 except (OSError,ValueError):item={}
 if not item.get('url') or item.get('enabled') is False:raise ValueError('Uzupełnij adres serwera MCP Home Assistanta.')
 headers=dict(item.get('http_headers',{}))
 for name,variable in item.get('env_http_headers',{}).items():
  if os.environ.get(variable):headers[name]=os.environ[variable]
 if item.get('bearer_token_env_var'):
  token=os.environ.get(item['bearer_token_env_var'])
  if token:headers['Authorization']='Bearer '+token
 return {'url':item['url'],'headers':headers,'source':'existing_configuration'}

def optional_mcp_connection(root,secrets=None):
 if _read(Path(root)/'voice_device.json',{}).get('standalone') is True:return None
 try:return mcp_connection(root,secrets)
 except ValueError:return None

def _fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def public_state(root):
 options=config(root);stored=secret(root);key=credentials(root)
 try:connection=mcp_connection(root);mcp_ready=True;source=connection['source']
 except ValueError:connection={};mcp_ready=False;source=None
 dependencies=all(importlib.util.find_spec(name) is not None for name in ('openai','mcp','httpx'))
 revision=_fingerprint({'config':options,'secret':stored,'environment_key':key,'connection':connection})
 check=_read(shared_root(root).parent/'runtime/openai_connection_check.json',{})
 if check.get('fingerprint')!=_fingerprint([options['model'],key,connection]):
  check={'ok':False,'stale':bool(check),'checked_at':check.get('checked_at')}
 return {**options,'revision':revision,'api_key_configured':bool(key),'api_key_source':'file' if stored.get('api_key') else 'environment' if key else None,
  'mcp_configured':mcp_ready,'mcp_source':source,'dependencies_ready':dependencies,'connection_check':check}

def _write(path,value,private=False):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);pending=path.with_name(path.name+'.pending-'+uuid.uuid4().hex)
 try:
  fd=os.open(str(pending),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,'w',encoding='utf-8') as output:json.dump(value,output,ensure_ascii=True,indent=2);output.write('\n')
  os.replace(pending,path)
  if private:os.chmod(path,0o600)
 finally:pending.unlink(missing_ok=True)

def save(root,data):
 from speaker_settings import config_lock
 if not isinstance(data,dict) or set(data)-{'expected_revision','backend','model','web_search','api_key','clear_api_key','mcp_url','mcp_token'}:raise ValueError('Nieprawidłowe ustawienia backendu AI.')
 expected=data.get('expected_revision')
 if not isinstance(expected,str):raise ValueError('Odśwież ustawienia AI przed zapisem.')
 for field in ('web_search','clear_api_key'):
  if field in data and type(data[field]) is not bool:raise ValueError('Nieprawidłowy przełącznik AI.')
 for field in ('api_key','mcp_url','mcp_token'):
  if field in data and (not isinstance(data[field],str) or len(data[field])>2048 or any(ord(c)<32 for c in data[field])):raise ValueError('Nieprawidłowy sekret lub adres MCP.')
 with config_lock(shared_root(root)):
  current=public_state(root)
  if current['revision']!=expected:raise ValueError('Ustawienia AI zmieniły się. Odśwież panel przed zapisem.')
  proposed=config(root);stored=secret(root)
  for field in ('backend','model','web_search'):
   if field in data:proposed[field]=data[field]
  if proposed['backend'] not in ('codex','openai'):raise ValueError('Wybierz Codex CLI lub OpenAI API.')
  if not isinstance(proposed['model'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}',proposed['model']):raise ValueError('Nieprawidłowa nazwa modelu API.')
  if data.get('clear_api_key'):stored.pop('api_key',None)
  if data.get('api_key'):
   if not data['api_key'].startswith('sk-') or len(data['api_key'])<20:raise ValueError('Nieprawidłowy format klucza OpenAI API.')
   stored['api_key']=data['api_key']
  if data.get('mcp_url'):
   try:url=urlsplit(data['mcp_url'])
   except ValueError:raise ValueError('Nieprawidłowy adres MCP.') from None
   if url.scheme not in ('http','https') or not url.hostname or url.username or url.password or url.fragment:raise ValueError('Nieprawidłowy adres HTTP serwera MCP.')
   stored['mcp_url']=data['mcp_url'];stored['mcp_token']=data.get('mcp_token','')
  elif data.get('mcp_token'):
   if not stored.get('mcp_url'):raise ValueError('Podaj adres MCP razem z tokenem.')
   stored['mcp_token']=data['mcp_token']
  key=stored.get('api_key') or os.environ.get('OPENAI_API_KEY','')
 checked=None
 if proposed['backend']=='openai':
  if not key:raise ValueError('Najpierw podaj klucz OpenAI API.')
  if not current['dependencies_ready']:raise ValueError('Zainstaluj biblioteki OpenAI API i MCP na serwerze.')
  from openai_api_backend import check_connection
  checked=check_connection(root,options=proposed,key=key,connection=optional_mcp_connection(root,stored))
 with config_lock(shared_root(root)):
  if public_state(root)['revision']!=expected:raise ValueError('Ustawienia AI zmieniły się podczas sprawdzania. Odśwież panel.')
  path=shared_root(root)/'assistant_backend.json';raw=_read(path,{})
  raw.update(backend=proposed['backend'],openai={k:proposed[k] for k in ('model','web_search')})
  _write(secret_path(root),stored,private=True);_write(path,raw)
  if checked:_write(shared_root(root).parent/'runtime/openai_connection_check.json',checked)
 return public_state(root)

def check(root):
 from openai_api_backend import check_connection
 result=check_connection(root)
 _write(shared_root(root).parent/'runtime/openai_connection_check.json',result)
 return public_state(root)
