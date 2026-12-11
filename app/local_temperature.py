"""Explicit read-only room temperature queries; no fuzzy matching or actions."""
import json,math,re
from pathlib import Path
from conversation_end import normalize

def lookup(question,root):
 p=Path(root)/'local_temperature_queries.json'
 if not p.exists():return None
 data=json.loads(p.read_text(encoding='utf-8-sig'))
 return data.get('queries',{}).get(normalize(question))

def answer(entry,result,root=None):
 from ha_intent_vocabulary import temperature_messages
 from speech_languages import selected
 messages=temperature_messages(selected(root) if root is not None else 'pl')
 entity=entry.get('entity_id','')
 if not re.fullmatch(r'sensor\.[a-z0-9_]+',entity):raise ValueError('Invalid temperature sensor')
 # ha_get_state can wrap a single-state record in data.
 data=result.get('data',result)
 if data.get('entity_id')!=entity:raise ValueError('Temperature entity mismatch')
 attributes=data.get('attributes',{})
 if attributes.get('device_class')!='temperature' or attributes.get('unit_of_measurement') not in ('°C','°F'):
  raise ValueError('Expected temperature sensor with a supported unit')
 try:value=float(data.get('state'))
 except (TypeError,ValueError):return messages['unavailable']
 if not math.isfinite(value):return messages['unavailable']
 unit=attributes['unit_of_measurement']
 if root is not None:
  from assistant_presentation import preferences,temperature
  target='°C' if preferences(root)['temperature_unit']=='celsius' else '°F'
  value=temperature(value,unit,target);unit=target
 text=f'{value:.1f}'.rstrip('0').rstrip('.').replace('.',messages['decimal_separator'])
 label=messages['units']['celsius' if unit=='°C' else 'fahrenheit']
 return messages['answer'].format(value=text,unit=label)
