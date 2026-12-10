"""Read-only firmware metadata for mDNS-discovered LAN speakers; no credentials."""
import concurrent.futures,ipaddress,json,re,ssl,time,urllib.request

class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):raise ValueError('Firmware endpoint redirected')

def _text(value):
 value=str(value) if type(value) is int else value
 return value if isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9._+ -]{1,120}',value) else None

def public_metadata(value):
 if not isinstance(value,dict):value={}
 cast=_text(value.get('cast_version'));build=_text(value.get('build_number'))
 checked=value.get('checked_at');checked=checked if type(checked) in (int,float) and 0<checked<=time.time()+60 else None
 return {'cast_version':cast,'build_number':build,'checked_at':checked,'status':'ok' if cast or build else 'unavailable'}

def read(address,timeout=1):
 ip=ipaddress.IPv4Address(address)
 if not ip.is_private or ip.is_loopback or ip.is_link_local:raise ValueError('LAN address required')
 result={'checked_at':time.time()}
 for scheme,port in (('http',8008),('https',8443)):
  try:
   # These local device endpoints use self-signed TLS. No credentials are sent.
   opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
   request=urllib.request.Request(f'{scheme}://{ip}:{port}/setup/eureka_info?options=detail',headers={'Accept':'application/json'})
   with opener.open(request,timeout=timeout) as response:raw=response.read(65537)
   if len(raw)>65536:continue
   value=json.loads(raw)
   if not isinstance(value,dict):continue
   result.update(cast_version=_text(value.get('cast_build_revision')),build_number=_text(value.get('build_version')))
   if result['cast_version'] or result['build_number']:break
  except Exception:continue
 return public_metadata(result)

def enrich(items):
 # Only addresses from the completed mDNS scan; never probe the subnet.
 with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
  futures={pool.submit(read,item['ip']):item for item in items}
  for future,item in futures.items():
   try:item['firmware']=future.result()
   except Exception:item['firmware']=public_metadata({})
 return items
