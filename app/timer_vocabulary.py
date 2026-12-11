"""Shared factory time vocabulary for compatibility parsers; user overrides are separate."""
import json
from pathlib import Path
from conversation_end import normalize
ASSETS=Path(__file__).parent/'assets'
def time_data(language):
 legacy=json.loads((ASSETS/'speech_compat/time_data.json').read_text(encoding='utf-8-sig'))['languages'].get(language)
 path=ASSETS/'local_commands'/(language+'.json')
 current=json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else None
 if current is None and legacy is None:raise ValueError('Missing timer vocabulary')
 value=current or legacy
 if current is not None and legacy is not None:
  value={'units':{key:list(dict.fromkeys(legacy['units'][key]+current['units'][key])) for key in current['units']},
         'numbers':{**legacy['numbers'],**current['numbers']}}
 units={}
 for key,scale in (('seconds',1),('minutes',60),('hours',3600)):
  for word in value['units'][key]:units[normalize(word)]=scale
 return units,{normalize(word):count for word,count in value['numbers'].items()}
def extra_numbers():
 return json.loads((ASSETS/'speech_compat/time_data.json').read_text(encoding='utf-8-sig'))['number_aliases']
