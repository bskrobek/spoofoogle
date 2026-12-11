"""Load application-owned spoken messages; user and device data stay unchanged."""
import json,re,string
from functools import lru_cache
from pathlib import Path
from speech_languages import selected
CATALOG=Path(__file__).parent/'assets/speech_messages/system.json'

def unique_object(pairs):
 value={}
 for key,item in pairs:
  if key in value:raise ValueError('Duplicate system message key')
  value[key]=item
 return value

def parameters(text):
 if not isinstance(text,str) or not text.strip() or len(text)>2000:raise ValueError('Invalid system message')
 fields=set()
 for _,field,spec,conversion in string.Formatter().parse(text):
  if field is not None:
   if not re.fullmatch('[a-z][a-z0-9_]*',field) or spec or conversion:raise ValueError('Invalid system message placeholder')
   fields.add(field)
 return fields

def validate_catalog(value):
 if not isinstance(value,dict) or set(value)!={'schema','languages'} or type(value['schema']) is not int or value['schema']!=1:raise ValueError('Invalid system message catalog')
 languages=value['languages']
 if not isinstance(languages,dict) or not isinstance(languages.get('en'),dict) or not languages['en']:raise ValueError('Missing English system messages')
 expected={key:parameters(text) for key,text in languages['en'].items()}
 if any(not isinstance(key,str) or not re.fullmatch('[a-z][a-z0-9_]*',key) for key in expected):raise ValueError('Invalid system message identifier')
 for code,messages in languages.items():
  if not isinstance(code,str) or not re.fullmatch('[a-z]{2,3}',code) or not isinstance(messages,dict) or set(messages)!=set(expected):raise ValueError('Incomplete system message translations')
  for key,text in messages.items():
   if parameters(text)!=expected[key]:raise ValueError('Mismatched system message placeholders')
 return languages

@lru_cache(maxsize=1)
def catalog():
 raw=CATALOG.read_bytes()
 if len(raw)>65536:raise ValueError('Oversized system message catalog')
 return validate_catalog(json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique_object))

def message(root,key,**values):
 languages=catalog();messages=languages.get(selected(root),languages['en'])
 return messages[key].format(**values)
