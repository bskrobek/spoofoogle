"""Explicit read-only room temperature queries; no fuzzy matching or actions."""
import json,math,re
from pathlib import Path
from conversation_end import normalize

def lookup(question,root):
 p=Path(root)/'local_temperature_queries.json'
 if not p.exists():return None
 data=json.loads(p.read_text(encoding='utf-8-sig'))
 return data.get('queries',{}).get(normalize(question))

def answer(entry,result):
 entity=entry.get('entity_id','')
 if not re.fullmatch(r'sensor\.[a-z0-9_]+',entity):raise ValueError('Invalid temperature sensor')
 # ha_get_state can wrap a single-state record in data.
 data=result.get('data',result)
 if data.get('entity_id')!=entity:raise ValueError('Temperature entity mismatch')
 attributes=data.get('attributes',{})
 if attributes.get('device_class')!='temperature' or attributes.get('unit_of_measurement')!='°C':
  raise ValueError('Expected Celsius temperature sensor')
 try:value=float(data.get('state'))
 except (TypeError,ValueError):return 'Czujnik temperatury w kuchni jest teraz niedostępny.'
 if not math.isfinite(value):return 'Czujnik temperatury w kuchni jest teraz niedostępny.'
 text=f'{value:.1f}'.rstrip('0').rstrip('.').replace('.',',')
 return f'Temperatura w kuchni wynosi {text} stopni Celsjusza.'
