"""Assistant identity and presentation settings, shared by every AI backend."""
import datetime,json,math,re
from zoneinfo import ZoneInfo
FIELDS=('assistant_name','grammatical_gender','temperature_unit','time_format','timezone')
def preferences(root):
 from agent_preferences import load
 value=load(root)
 return {key:value[key] for key in FIELDS}
def local_time(root,now=None):
 value=preferences(root);instant=now or datetime.datetime.now(datetime.timezone.utc)
 if instant.tzinfo is None:raise ValueError('Expected timezone-aware time')
 return instant.astimezone() if value['timezone']=='server' else instant.astimezone(ZoneInfo(value['timezone']))
def clock_context(root,now=None):
 value=preferences(root);instant=local_time(root,now)
 return {'iso8601':instant.isoformat(),'timezone':value['timezone'],'zone_name':instant.tzname(),'display':instant.strftime('%H:%M') if value['time_format']=='24h' else instant.strftime('%I:%M')+(' AM' if instant.hour<12 else ' PM'),'time_format':value['time_format']}
def instruction(root,language):
 from assistant_instruction_catalog import presentation_instruction
 return presentation_instruction(preferences(root),language)

def temperature(value,source,target):
 value=float(value)
 if not math.isfinite(value) or source not in ('°C','°F'):raise ValueError('Invalid temperature')
 return value if source==target else (value-32)*5/9 if target=='°C' else value*9/5+32
def format_temperatures(text,root):
 from speech_languages import selected
 from ha_intent_vocabulary import temperature_catalog,temperature_messages
 target='°C' if preferences(root)['temperature_unit']=='celsius' else '°F';language=selected(root)
 messages=temperature_messages(language)
 labels={text for item in temperature_catalog().values() for text in item['units'].values()}
 pattern=r'(?<![\w.,])(-?\d+(?:[.,]\d+)?)\s*('+ '|'.join(re.escape(label) for label in sorted(labels,key=len,reverse=True))+r'|°\s*[CF]|(?:stopni(?:e|a)?\s+|degrees?\s+)?(?:Celsjusza|Celsius|Fahrenheita|Fahrenheit))\b'
 def convert(match):
  unit=match[2];source='°F' if 'f' in unit.casefold() else '°C'
  number=temperature(match[1].replace(',','.'),source,target)
  rendered=f'{number:.1f}'.rstrip('0').rstrip('.')
  rendered=rendered.replace('.',messages['decimal_separator'])
  label=messages['units']['celsius' if target=='°C' else 'fahrenheit']
  return rendered+' '+label
 return re.sub(pattern,convert,text,flags=re.IGNORECASE)
