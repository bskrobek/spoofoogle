"""Shared HTTP HA MCP settings, with a matching Codex CLI server configuration."""
import json,math,re,tomllib
from pathlib import Path
from urllib.parse import urlsplit
from ai_backend_settings import public_state,secret,secret_path,shared_root,_write
from speaker_settings import config_lock

REQUIRED_TOOLS={'ha_get_skill_guide','ha_get_device','ha_call_service','ha_list_floors_areas'}

def _toml(value):
 if isinstance(value,str):return json.dumps(value,ensure_ascii=False)
 if isinstance(value,bool):return 'true' if value else 'false'
 if isinstance(value,int):return str(value)
 if isinstance(value,float) and math.isfinite(value):return repr(value)
 if isinstance(value,list):return '['+', '.join(_toml(v) for v in value)+']'
 if isinstance(value,dict):return '{'+', '.join(_toml(k)+' = '+_toml(v) for k,v in value.items())+'}'
 raise ValueError('Nieobsługiwany format istniejącej konfiguracji MCP. Zachowano pliki.')

def _codex_text(raw,url,token):
 parsed=tomllib.loads(raw);old=parsed.get('mcp_servers',{}).get('home-assistant',{})
 server=dict(old) if old.get('url')==url else {}
 for key in ('command','args','env','cwd'):server.pop(key,None)
 if token:
  server.pop('bearer_token_env_var',None);server.pop('env_http_headers',None)
  server['http_headers']={**server.get('http_headers',{}),'Authorization':'Bearer '+token}
 elif old.get('url')!=url:server.pop('http_headers',None)
 server.update(url=url,enabled=True)
 lines=[];skip=False
 for line in raw.splitlines(keepends=True):
  if re.match(r'^\s*\[',line):
   skip=False
   if not re.match(r'^\s*\[\[',line):
    try:
     tree=tomllib.loads(line+'\n__spoofoogle_marker__ = true\n')
     skip='home-assistant' in tree.get('mcp_servers',{})
    except tomllib.TOMLDecodeError:pass
  if not skip:lines.append(line)
 rendered=''.join(lines).rstrip()+'\n\n[mcp_servers.home-assistant]\n'+''.join(_toml(k)+' = '+_toml(v)+'\n' for k,v in server.items())
 try:result=tomllib.loads(rendered)
 except tomllib.TOMLDecodeError:raise ValueError('Nie można bezpiecznie zmienić istniejącej konfiguracji MCP. Zachowano pliki.') from None
 if result.get('mcp_servers',{}).get('home-assistant')!=server:raise ValueError('Nie potwierdzono konfiguracji MCP.')
 return rendered

def _private_text(path,text):
 import os,tempfile
 path.parent.mkdir(parents=True,exist_ok=True)
 fd,pending=tempfile.mkstemp(prefix='.mcp-',dir=path.parent)
 try:
  with os.fdopen(fd,'w',encoding='utf-8') as out:out.write(text)
  os.chmod(pending,0o600);os.replace(pending,path)
 finally:
  if os.path.exists(pending):os.unlink(pending)

def save(root,data):
 if not isinstance(data,dict) or set(data)-{'expected_revision','url','token'} or not isinstance(data.get('expected_revision'),str):raise ValueError('Nieprawidłowe ustawienia MCP.')
 url=data.get('url');token=data.get('token','')
 if any(not isinstance(v,str) or len(v)>2048 or any(ord(c)<32 for c in v) for v in (url,token)):raise ValueError('Nieprawidłowy adres lub token MCP.')
 if not url:
  from ai_backend_settings import mcp_connection
  url=mcp_connection(root)['url']
 try:parsed=urlsplit(url);parsed.port
 except ValueError:raise ValueError('Nieprawidłowy adres HTTP serwera MCP.') from None
 if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:raise ValueError('Nieprawidłowy adres HTTP serwera MCP.')
 path=Path.home()/'.codex/config.toml'
 with config_lock(shared_root(root)):
  if public_state(root)['revision']!=data['expected_revision']:raise ValueError('Ustawienia AI zmieniły się. Odśwież panel przed zapisem.')
  if data.get('url')=='' and not token:return public_state(root)
  raw=path.read_text(encoding='utf-8') if path.exists() else ''
  stored=secret(root);same=stored.get('mcp_url')==url
  if not token and same:token=stored.get('mcp_token','')
  if not token:
   old=tomllib.loads(raw).get('mcp_servers',{}).get('home-assistant',{})
   auth=old.get('http_headers',{}).get('Authorization','')
   if old.get('url')==url and auth.startswith('Bearer '):token=auth[7:]
  rendered=_codex_text(raw,url,token)
  previous=path.exists()
  _private_text(path,rendered)
  try:_write(secret_path(root),{**stored,'mcp_url':url,'mcp_token':token},private=True)
  except Exception:
   if previous:_private_text(path,raw)
   else:path.unlink(missing_ok=True)
   raise
 return public_state(root)

def check(root):
 import time
 from ai_backend_settings import mcp_connection,_fingerprint
 try:connection=mcp_connection(root)
 except ValueError:connection={}
 result=_check(root)
 _write(shared_root(root).parent/'runtime/mcp_connection_check.json',
        {**result,'checked_at':time.time(),'fingerprint':_fingerprint(connection)},private=True)
 if result.get('ok'):_enable_local_default(root)
 return result

def _enable_local_default(root):
 from speaker_settings import initialize,_base,settings,save
 from panel_data import read_json
 root=shared_root(root);initialize(root)
 current=settings(root,'all')
 if 'enabled' not in read_json(_base(root)/'ha_local_assist.json',{}):
  try:save(root,'all',{'local_first':True,'expected_revision':current['revision']})
  except ValueError:pass  # A newer explicit user choice takes precedence.

def _check(root):
 from ha_entity_catalog import Client
 from ai_backend_settings import mcp_connection
 from ha_local_assist import unpack
 try:
  # The client normally uses the module root; pass a private temporary config to
  # check precisely the selected shared connection without changing HA.
  import tempfile
  connection=mcp_connection(root)
  with tempfile.TemporaryDirectory(prefix='mcp-check-') as folder:
   path=Path(folder)/'config.toml';_private_text(path,'[mcp_servers.home-assistant]\nurl = '+_toml(connection['url'])+'\nhttp_headers = '+_toml(connection['headers'])+'\n')
   client=Client(timeout=5,config_path=path)
   unpack(client.rpc('tools/call',{'name':'ha_get_skill_guide','arguments':{}}))
   names=set();cursor=None
   for _ in range(10):
    page=client.rpc('tools/list',{'cursor':cursor} if cursor else {})
    names.update(t.get('name') for t in page.get('tools',[]) if isinstance(t,dict));cursor=page.get('nextCursor')
    if not cursor:break
   else:raise ValueError('Incomplete tool list')
   if not REQUIRED_TOOLS<=names:return {'ok':False,'message':'Serwer MCP nie udostępnia wymaganych narzędzi HA.'}
   # Verify HA registry access, rather than only the MCP server handshake.
   result=unpack(client.rpc('tools/call',{'name':'ha_call_service','arguments':{'ws_command':'config/area_registry/list','data':{}}}))
   if not isinstance(result.get('result'),list):raise ValueError('Invalid registry response')
   return {'ok':True,'message':'Połączenie z Home Assistant potwierdzone. Możesz pobrać pokoje i przygotować głośnik.'}
 except Exception:
  return {'ok':False,'message':'Nie można połączyć się z HA przez MCP. Sprawdź adres, token i działanie serwera MCP.'}
