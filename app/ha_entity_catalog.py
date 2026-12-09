"""Cache entity identities through the configured MCP; never cache live states."""
import json
import os
from pathlib import Path
import tempfile
import time
import tomllib
from speech_preferences import load as load_speech_preferences
import unicodedata
import urllib.request
from urllib.parse import urlsplit

ROOT=Path(__file__).parent
from ai_backend_settings import shared_root
CACHE=shared_root(ROOT)/'ha_entity_catalog.json'
MCP_TIMEOUT_SECONDS=12

# Vocabulary only; never select an action or discard other room candidates.
AREA_VOCABULARY={
    'office': ('gabinet', 'gabinec', 'biur'),
    'bathroom': ('lazien',), 'bedroom': ('sypial',),
    'kitchen': ('kuchni',), 'living room': ('salon',),
    'hallway': ('korytarz', 'przedpok'), 'wardrobe': ('garderob',),
}



def refresh_in_background():
    try:
        if time.time()-CACHE.stat().st_mtime<900:return
    except OSError:pass
    from ha_catalog_sync import request_sync
    try:request_sync(ROOT,wait=0)
    except Exception:pass  # Keep the last known catalog if scheduling is unavailable.


class Client:
    def __init__(self,timeout=MCP_TIMEOUT_SECONDS,config_path=None):
        self.timeout=timeout
        if config_path is None:
            from ai_backend_settings import mcp_connection
            connection=mcp_connection(ROOT)
            entry={'url':connection['url'],'http_headers':connection['headers']}
        else:entry=tomllib.loads(Path(config_path).read_text(encoding='utf-8'))['mcp_servers']['home-assistant']
        self.url=entry['url']
        parsed=urlsplit(self.url)
        if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            raise ValueError('Invalid configured HA MCP endpoint')
        self.headers=dict(entry.get('http_headers',{}))
        self.headers.update({'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
        self.serial=0
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        response=self.rpc('initialize',{'protocolVersion':'2025-03-26','capabilities':{},
            'clientInfo':{'name':'mini-entity-catalog','version':'1'}})
        self.headers['MCP-Protocol-Version']=response.get('protocolVersion','2025-03-26')
        self.rpc('notifications/initialized',{},notification=True)

    def rpc(self,method,params,notification=False):
        self.serial+=1
        payload={'jsonrpc':'2.0','method':method,'params':params}
        if not notification: payload['id']=self.serial
        request=urllib.request.Request(self.url,data=json.dumps(payload).encode(),headers=self.headers)
        with self.opener.open(request,timeout=self.timeout) as response:
            if response.headers.get('Mcp-Session-Id'):
                self.headers['Mcp-Session-Id']=response.headers['Mcp-Session-Id']
            raw=response.read(4_000_001)
        if notification: return {}
        if len(raw)>4_000_000: raise ValueError('MCP reply exceeds bound')
        if raw.lstrip().startswith(b'{'):
            reply=json.loads(raw)
        else:
            messages=[json.loads(line[5:].strip()) for line in raw.splitlines() if line.startswith(b'data:')]
            reply=next(item for item in messages if item.get('id')==self.serial)
        if 'error' in reply:
            error=RuntimeError('MCP call failed')
            error.safe_diagnostic={'stage':method,'rpc_code':reply['error'].get('code')}
            raise error
        return reply['result']


def refresh(root=None,deadline=None):
    """Fetch one coherent metadata snapshot through read-only HA WebSocket commands."""
    started=time.monotonic();deadline=deadline or started+30
    cache=shared_root(root)/'ha_entity_catalog.json' if root is not None else CACHE
    client=Client(timeout=MCP_TIMEOUT_SECONDS)
    def tool(name,arguments):
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('Catalog sync budget exceeded')
        client.timeout=min(MCP_TIMEOUT_SECONDS,remaining)
        from ha_local_assist import unpack
        return unpack(client.rpc('tools/call',{'name':name,'arguments':arguments}))
    tool('ha_get_skill_guide',{'file':'references/device-control.md'})
    def read(command):
        value=tool('ha_call_service',{'ws_command':command,'data':{}}).get('result')
        if not isinstance(value,list) or len(value)>10000:raise ValueError('Invalid registry snapshot')
        return value
    states=read('get_states')
    registry={r['entity_id']:r for r in read('config/entity_registry/list') if isinstance(r,dict) and isinstance(r.get('entity_id'),str)}
    devices={r['id']:r for r in read('config/device_registry/list') if isinstance(r,dict) and isinstance(r.get('id'),str)}
    areas={r['area_id']:r.get('name') for r in read('config/area_registry/list') if isinstance(r,dict) and isinstance(r.get('area_id'),str)}
    entities=[];seen=set()
    for state in states:
        if not isinstance(state,dict) or not isinstance(state.get('entity_id'),str):raise ValueError('Invalid state identity')
        ident=state['entity_id'];entry=registry.get(ident,{})
        if ident in seen or entry.get('disabled_by') or entry.get('hidden_by'):continue
        seen.add(ident);device=devices.get(entry.get('device_id'),{})
        area=entry.get('area_id');visited=set()
        for _ in range(10):
            if area or not device:break
            area=device.get('area_id')
            parent=device.get('via_device_id')
            if parent in visited:break
            visited.add(parent);device=devices.get(parent,{})
        attributes=state.get('attributes') or {}
        name=attributes.get('friendly_name') or entry.get('name') or entry.get('original_name') or ident
        if not isinstance(name,str):name=ident
        item={'entity_id':ident,'friendly_name':name}
        if isinstance(areas.get(area),str):item['area']=areas[area]
        entities.append(item)
    report={'updated':time.time(),'entities':entities,'count':len(entities),'refresh_seconds':round(time.monotonic()-started,3),'contains_live_states':False,'source':'read_only_websocket_registries'}
    cache.parent.mkdir(parents=True,exist_ok=True)
    descriptor,pending=tempfile.mkstemp(prefix='.ha_catalog_',dir=cache.parent)
    try:
        with os.fdopen(descriptor,'w',encoding='utf-8') as output:json.dump(report,output,ensure_ascii=False)
        os.replace(pending,cache)
    finally:
        if os.path.exists(pending):os.unlink(pending)
    return {key:value for key,value in report.items() if key!='entities'}


def context(question):
    try:
        report=json.loads(CACHE.read_text(encoding='utf-8'))
        if time.time()-report['updated']>3600: return []
    except (OSError,ValueError,KeyError): return []
    def normalize(text):
        return ''.join(c for c in unicodedata.normalize('NFKD',text.lower().replace('ł','l')) if not unicodedata.combining(c))
    query=normalize(question)
    domains=set()
    for domain,words in {'light':['swiatl','lamp','oswietl'], 'climate':['ogrzew','termostat'],
        'cover':['rolet','zaluz'], 'media_player':['muzyk','telewiz','glosnik'],
        'sensor':['temperatur','wilgotn','czujnik'], 'switch':['gniazd','przelacznik']}.items():
        if any(word in query for word in words): domains.add(domain)
    room_aliases=load_speech_preferences(ROOT)['room_aliases']
    candidates=[]
    for item in report['entities']:
        if item['entity_id'].split('.')[0] not in domains: continue
        clean={key:item[key] for key in ('entity_id','friendly_name','area') if key in item}
        area=normalize(str(clean.get('area') or ''))
        stems=room_aliases.get(area, ())
        if stems: clean['polish_area_word_stems']=list(stems)
        relevant=bool(area and area in query) or any(normalize(stem) in query for stem in stems)
        candidates.append((relevant,clean))
    candidates.sort(key=lambda pair:not pair[0])
    return [item for _,item in candidates[:80]]


def prefetch_states(question):
    """Read-only light questions: fetch fresh state once, not an old cache value."""
    query=''.join(c for c in unicodedata.normalize('NFKD',question.lower().replace('ł','l')) if not unicodedata.combining(c))
    light_hint=any(word in query for word in ('swiatl','lamp','oswietl'))
    light_hint|='swiat' in query and any(word in query for word in ('wlacz','wylacz','ktore','sprawdz'))
    if not light_hint: return None
    if any(word in query for word in ('wlacz ','wylacz ','ustaw','zgas','zapal','przelacz')): return None
    if not any(word in query for word in ('jakie','ktore','czy ','sprawdz','stan','wlaczone','wylaczone')): return None
    started=time.monotonic()
    try:
        result=Client(timeout=3).rpc('tools/call',{'name':'ha_search','arguments':{
            'query':'light.','domain_filter':'light','limit':100,
            'result_fields':['entity_id','friendly_name','state','is_group'],'fields':['entities']}})
        data=result.get('structuredContent')
        if data is None:
            data=json.loads(next(item['text'] for item in result.get('content',[]) if item.get('type')=='text'))
        if result.get('isError') or data.get('success') is False or data.get('partial') or 'entities' not in data:
            return None
        return {'source':'Home Assistant MCP ha_search','fetched_unix':time.time(),
            'elapsed_seconds':round(time.monotonic()-started,3),
            'complete':not data.get('has_more',False),
            'entities':[{key:item[key] for key in ('entity_id','friendly_name','state','is_group') if key in item}
                for item in data['entities'] if item.get('entity_id','').startswith('light.')]}
    except Exception:
        return None  # Codex can still use its regular MCP tools.


if __name__=='__main__':
    try:
        print(json.dumps(refresh()))
    except Exception as error:
        # HTTP errors include credential-bearing URLs: never print their message.
        print(json.dumps({'success':False,'error_type':type(error).__name__,
                          'diagnostic':getattr(error,'safe_diagnostic',None)}))
        raise SystemExit(1)
