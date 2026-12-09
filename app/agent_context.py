"""Explicit household facts plus supplementary speaker facts; no conversation storage."""
import json
from pathlib import Path
LIMITS={'shared':6000,'speaker':3000}
SHARED_BOUNDARY='# Lokalnie zainstalowana instrukcja Home Assistant Best Practices'

def validate(data):
 if not isinstance(data,dict) or set(data)-set(LIMITS):raise ValueError('Nieznane pole kontekstu.')
 for key,value in data.items():
  if not isinstance(value,str) or len(value)>LIMITS[key] or any(ord(c)<32 and c not in '\n\r\t' for c in value):raise ValueError('Nieprawidłowy kontekst lub przekroczony limit tekstu.')
 return {key:data.get(key,'').strip() for key in LIMITS}

def load(root):
 path=Path(root)/'agent_context.json'
 value=validate(json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {})
 text=instructions(root)
 if SHARED_BOUNDARY in text:value['shared']=text.split(SHARED_BOUNDARY,1)[0].strip()
 return value


DEVICE_FIELDS=('standalone','ha_room','ha_area_id','name','room','ip_address','cast_entity_id','music_assistant_entity_id','music_assistant_config_entry_id')
def device(root):
 path=Path(root)/'voice_device.json'
 value=json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
 return {key:value[key] for key in DEVICE_FIELDS if key in value}

def instructions(root):
 path=Path(root)/'voice_agent/AGENTS.md'
 return path.read_text(encoding='utf-8-sig') if path.exists() else ''

def effective(root):
 from speech_languages import instruction,selected
 return {'configured_context':load(root),'current_voice_device':device(root),
         'speech_language':selected(root),'system_instructions':instructions(root)+'\n\n'+instruction(root)}


def save_shared(root,value):
 """Edit the actual shared instruction section, preserving technical references."""
 import os,uuid
 path=Path(root)/'voice_agent/AGENTS.md'
 text=instructions(root)
 if SHARED_BOUNDARY not in text:return
 target=path.resolve();tail=text.split(SHARED_BOUNDARY,1)[1]
 content=(value.strip()+'\n\n' if value.strip() else '')+SHARED_BOUNDARY+tail
 pending=target.with_name(target.name+'.pending-'+uuid.uuid4().hex)
 try:
  pending.write_text(content,encoding='utf-8');os.replace(pending,target)
 finally:pending.unlink(missing_ok=True)

def shared_source(root):
 return 'voice_agent/AGENTS.md' if SHARED_BOUNDARY in instructions(root) else 'agent_context.json'
