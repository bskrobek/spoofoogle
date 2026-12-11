"""Shared factory time vocabulary for compatibility parsers; user overrides are separate."""
import json
from pathlib import Path
from conversation_end import normalize
ASSETS=Path(__file__).parent/'assets'
def time_data(language):
 if language in ('pl','en'):
  value=json.loads((ASSETS/'local_commands'/(language+'.json')).read_text(encoding='utf-8-sig'))
 else:
  value=json.loads((ASSETS/'speech_compat/time_data.json').read_text(encoding='utf-8-sig'))['languages'][language]
 units={}
 for key,scale in (('seconds',1),('minutes',60),('hours',3600)):
  for word in value['units'][key]:units[normalize(word)]=scale
 return units,{normalize(word):count for word,count in value['numbers'].items()}
def extra_numbers():
 return json.loads((ASSETS/'speech_compat/time_data.json').read_text(encoding='utf-8-sig'))['number_aliases']
