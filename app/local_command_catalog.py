"""Versioned factory command catalogs. User overrides live in speech_preferences.json."""
import copy,json,re
from functools import lru_cache
from pathlib import Path
from conversation_end import normalize

ACTIONS=('timer_create','timer_cancel','timer_cancel_all','timer_list','timer_silence','timer_stop','conversation_end','ha_sync','ha_sync_status')
PACK_DIRECTORY=Path(__file__).parent/'assets/local_commands'
UNIT_NAMES=('seconds','minutes','hours')
def language_code(value):
    value=value.lower().replace('_','-').split('-')[0] if isinstance(value,str) else 'en'
    return value if re.fullmatch(r'[a-z]{2,3}|auto',value) else 'en'

def validate_pack(value,language):
    if not isinstance(value,dict) or set(value)!={'schema','language','phrases','units','numbers'} or type(value['schema']) is not int or value['schema']!=1 or value['language']!=language:raise ValueError('Invalid command catalog header')
    phrases=value['phrases'];units=value['units'];numbers=value['numbers']
    if not isinstance(phrases,dict) or set(phrases)!=set(ACTIONS):raise ValueError('Incomplete command catalog')
    seen={}
    for action,rows in phrases.items():
        if not isinstance(rows,list) or len(rows)>40:raise ValueError('Invalid catalog phrases')
        for phrase in rows:
            if not isinstance(phrase,str) or not 1<=len(phrase)<=160 or any(ord(c)<32 for c in phrase):raise ValueError('Invalid catalog phrase')
            slots=re.findall(r'\{([^{}]*)\}',phrase)
            allowed={'duration','name'} if action=='timer_create' else {'name'} if action=='timer_cancel' else set()
            if set(slots)-allowed or any(slots.count(s)>1 for s in slots) or re.search('[{}]',re.sub(r'\{[^{}]*\}','',phrase)):raise ValueError('Invalid catalog template')
            if action=='timer_create' and 'duration' not in slots or not normalize(phrase.split('{',1)[0]):raise ValueError('Invalid catalog command')
            key=normalize(phrase);other=seen.get(key)
            if other and other!=action and {other,action}!={'conversation_end','timer_stop'}:raise ValueError('Conflicting catalog commands')
            seen[key]=action
    if not isinstance(units,dict) or set(units)!=set(UNIT_NAMES) or not isinstance(numbers,dict) or len(numbers)>80:raise ValueError('Invalid catalog time data')
    vocabulary={}
    for unit,rows in units.items():
        if not isinstance(rows,list) or not 1<=len(rows)<=20:raise ValueError('Invalid catalog units')
        for word in rows:
            if not isinstance(word,str) or not 1<=len(word)<=40 or not normalize(word).isalpha() or len(normalize(word).split())!=1:raise ValueError('Invalid catalog unit')
            key=normalize(word)
            if key in vocabulary and vocabulary[key]!=unit:raise ValueError('Conflicting catalog units')
            vocabulary[key]=unit
    normalized_numbers={}
    for word,count in numbers.items():
        if not isinstance(word,str) or not 1<=len(word)<=40 or not 1<=len(normalize(word).split())<=4 or not all(part.isalpha() for part in normalize(word).split()) or type(count) is not int or not 1<=count<=86400:raise ValueError('Invalid catalog number')
        key=normalize(word)
        if key in vocabulary or key in normalized_numbers and normalized_numbers[key]!=count:raise ValueError('Conflicting catalog number')
        normalized_numbers[key]=count
    return copy.deepcopy(value)

def unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('Duplicate catalog key')
        result[key]=value
    return result

@lru_cache(maxsize=32)
def _load(path,mtime,size,language):
    if size>65536:raise ValueError('Oversized command catalog')
    return validate_pack(json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=unique_object),language)

def load_pack(language):
    if not re.fullmatch(r'[a-z]{2,3}',language):raise ValueError('Invalid catalog language')
    path=PACK_DIRECTORY/(language+'.json')
    if path.is_symlink():raise ValueError('Catalog symlink')
    info=path.stat()
    return copy.deepcopy(_load(str(path),info.st_mtime_ns,info.st_size,language))

def catalog(language):
    code=language_code(language)
    if code!='auto':
        try:return load_pack(code)
        except (OSError,ValueError,TypeError,KeyError):pass
    return load_pack('en')
