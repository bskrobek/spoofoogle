"""Conservative privacy checks for exported interoperability fixtures."""
import re
from pathlib import Path
TYPES={b'assistant.api.params.RequestLoggingParams',b'assistant.api.params.ResponseLoggingParams',b'assistant.api.params.QueryContextParams'}

def _fields(data):
 offset=0;result=[]
 def number():
  nonlocal offset
  value=0
  for shift in range(0,70,7):
   if offset>=len(data):raise ValueError('Short varint')
   byte=data[offset];offset+=1;value|=(byte&127)<<shift
   if byte<128:return value
  raise ValueError('Long varint')
 while offset<len(data):
  tag=number();field,wire=tag>>3,tag&7
  if not field:raise ValueError('Invalid field')
  if wire==0:value=number()
  elif wire in (1,2,5):
   size=number() if wire==2 else 8 if wire==1 else 4
   if offset+size>len(data):raise ValueError('Short value')
   value=data[offset:offset+size];offset+=size
  else:raise ValueError('Unsupported wire')
  result.append((field,wire,value))
 return result

def fixture_problems(root):
 problems=[]
 for name in ('control_config.grpc','speech_template.grpc'):
  path=Path(root)/'app/assets'/name
  if not path.is_file():continue
  relative='app/assets/'+name;data=path.read_bytes();offset=0;frame=0
  def flag(reason):
   item={'path':relative,'reason':reason}
   if item not in problems:problems.append(item)
  def visit(raw,depth=0):
   if depth>24:flag('fixture_depth_limit');return
   try:fields=_fields(raw)
   except ValueError:return
   if any(n==1 and w==2 and value in TYPES for n,w,value in fields):
    if any(n==2 and w==2 and value for n,w,value in fields):flag('fixture_query_or_logging_payload')
   if name=='speech_template.grpc' and frame==4 and depth==0:
    for n,w,value in fields:
     if n==116159443 and w==2:
      if any(a in (2,19) and b==2 and c for a,b,c in _fields(value)):flag('fixture_opaque_session_context')
   for n,w,value in fields:
    if w==0 and value>1_000_000_000:
     if not (946684800000<=value<=946684800999 or 946684800000000<=value<=946684800000999):flag('fixture_original_numeric_metadata')
    if w!=2:continue
    try:text=value.decode('ascii')
    except UnicodeDecodeError:text=''
    if re.fullmatch(r'[a-fA-F0-9]{32}',text):
     if not re.fullmatch(r'00000000000040008000[0-9a-f]{12}',text):flag('fixture_nonconstant_identifier')
    elif re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}',text):
     if not re.fullmatch(r'00000000-0000-4000-8000-[0-9a-f]{12}',text):flag('fixture_nonconstant_identifier')
    elif re.fullmatch(r'C#\d+',text) and set(text[2:])!={'0'}:flag('fixture_account_identifier')
    visit(value,depth+1)
  while offset<len(data):
   if offset+5>len(data) or data[offset]!=0:flag('invalid_fixture_framing');break
   size=int.from_bytes(data[offset+1:offset+5],'big');end=offset+5+size
   if size>2_000_000 or end>len(data):flag('invalid_fixture_framing');break
   visit(data[offset+5:end]);offset=end;frame+=1
 return problems
