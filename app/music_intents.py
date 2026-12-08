"""Locale-specific HassIL sentences; no STT misspellings in the executor."""
import json,re
from functools import lru_cache
from pathlib import Path
from hassil import Intents,recognize

@lru_cache(maxsize=1)
def supported_languages():
    result={}
    for path in sorted((Path(__file__).parent/'assets/music_intents').glob('*.json')):
        if re.fullmatch('[a-z]{2,3}',path.stem):
            data=json.loads(path.read_text(encoding='utf-8'))
            result[path.stem]=data.get('label',path.stem)
    return result

@lru_cache(maxsize=32)
def pack(language):
    code=language.lower().split('-')[0]
    if not re.fullmatch('[a-z]{2,3}',code):return None
    path=Path(__file__).parent/'assets/music_intents'/(code+'.json')
    if not path.is_file():return None
    data=json.loads(path.read_text(encoding='utf-8'))
    return Intents.from_dict(data['sentences']),data['responses']

def artist_request(text,language='pl',aliases=None):
    locale=pack(language)
    if locale is None or not isinstance(text,str) or len(text)>500:return None
    aliases=aliases or {}
    # Optional USER data, matching the complete utterance; never fuzzy actions.
    text=next((v for k,v in aliases.items() if k.casefold()==text.strip().casefold()),text)
    result=recognize(text,locale[0])
    if result is None:return None
    entity=result.entities.get('search_query')
    value=entity.value if entity is not None else None
    if not isinstance(value,str) or not 1<=len(value.strip())<=120:return None
    return value.strip()

def response(language,key,**values):
    locale=pack(language)
    if locale is None:raise ValueError('Unsupported music locale')
    return locale[1][key].format(**values)


@lru_cache(maxsize=32)
def control_pack(language):
    code=language.lower().split('-')[0]
    if not re.fullmatch('[a-z]{2,3}',code):return None
    path=Path(__file__).parent/'assets/music_intents'/(code+'.json')
    if not path.is_file():return None
    data=json.loads(path.read_text(encoding='utf-8')).get('controls')
    if not data:return None
    # Normalize BOTH fixed templates and input; never wildcard artist names.
    for intent in data['intents'].values():
        for block in intent['data']:
            block['sentences']=[''.join(sentence.split()) for sentence in block['sentences']]
    return Intents.from_dict(data)

def control_request(text,language='pl',aliases=None):
    if not isinstance(text,str) or len(text)>500:return None
    intents=control_pack(language)
    if intents is None:return None
    text=next((v for k,v in (aliases or {}).items() if k.casefold()==text.strip().casefold()),text)
    result=recognize(''.join(text.split()),intents)
    if result is None:return None
    return {'HassMediaStop':'stop','HassMediaPause':'pause'}.get(result.intent.name)
