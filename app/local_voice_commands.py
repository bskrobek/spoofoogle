"""User-editable exact local commands, selected by Whisper's configured language.

Profiles contain literal phrases and bounded {duration}/{name} templates, never
regular expressions or executable code. Device scope is speech_preferences.json.
"""
import copy,re
from functools import lru_cache
from conversation_end import normalize,DEFAULT_PHRASES

ACTIONS=('timer_create','timer_cancel','timer_cancel_all','timer_list','timer_silence','timer_stop','conversation_end','ha_sync','ha_sync_status')
SYNC_COMMANDS={
 'pl':('zsynchronizuj urządzenia','synchronizuj urządzenia','odśwież urządzenia','odśwież listę urządzeń','zsynchronizuj encje','zsynchronizuj urządzenia z home assistanta'),
 'en':('sync devices','synchronize devices','refresh devices','refresh device list','sync home assistant devices','refresh home assistant devices')}
STATUS_COMMANDS={'pl':('status synchronizacji urządzeń','sprawdź synchronizację urządzeń'),'en':('device sync status','check device sync')}
DEFAULTS={
 'pl':{'timer_create':['ustaw timer na {duration}','ustaw timer na {duration} o nazwie {name}'],
       'timer_cancel':['anuluj timer','wyłącz timer','anuluj timer {name}'],
       'timer_cancel_all':['anuluj wszystkie timery','usuń wszystkie timery'],
       'timer_list':['ile zostało na timerze','ile czasu zostało na timerze','ile zostało do końca timera','pokaż timery','jakie są timery','ile zostało na minutniku','ile czasu zostało','ile zostało'],
       'timer_silence':['wycisz timer','wycisz minutnik','ucisz timer','zatrzymaj dzwonienie'],
       'timer_stop':['stop','stop proszę'],'conversation_end':DEFAULT_PHRASES},
 'en':{'timer_create':['set a timer for {duration}','set a timer for {duration} named {name}'],
       'timer_cancel':['cancel timer','stop timer','turn off timer','cancel timer {name}'],
       'timer_cancel_all':['cancel all timers','delete all timers'],
       'timer_list':['list timers','show timers','how much time is left','how much time is left on the timer'],
       'timer_silence':['silence timer','silence the timer','mute timer','mute the timer','stop ringing'],
       'timer_stop':['stop','stop please'],'conversation_end':['stop','stop please','thank you','thanks','that is all',"that's all"]}}
for code in DEFAULTS:
 DEFAULTS[code].update(ha_sync=list(SYNC_COMMANDS[code]),ha_sync_status=list(STATUS_COMMANDS[code]))


def validate_profiles(value):
 if not isinstance(value,dict) or len(value)>12:raise ValueError('Nieprawidłowe profile komend głosowych.')
 result={};total=0
 for language,item in value.items():
  if not isinstance(language,str) or not re.fullmatch(r'[a-z]{2,3}|auto',language):raise ValueError('Nieprawidłowy język komend.')
  if not isinstance(item,dict) or set(item)-{'use_defaults','phrases','units','numbers','replace_actions','replace_units','replace_numbers'}:raise ValueError('Nieprawidłowy profil komend.')
  replaced=item.get('replace_actions',[])
  if not isinstance(replaced,list) or len(replaced)>len(ACTIONS) or any(x not in ACTIONS for x in replaced):raise ValueError('Nieprawidłowy wybór zastępowanych komend.')
  replaced_units=item.get('replace_units',[])
  if not isinstance(replaced_units,list) or len(replaced_units)>3 or any(x not in ('seconds','minutes','hours') for x in replaced_units) or type(item.get('replace_numbers',False)) is not bool:raise ValueError('Nieprawidłowy zestaw jednostek lub liczebników.')
  enabled=item.get('use_defaults',True)
  if type(enabled) is not bool:raise ValueError('Nieprawidłowy wybór komend domyślnych.')
  phrases=item.get('phrases',{});units=item.get('units',{});numbers=item.get('numbers',{})
  if not isinstance(phrases,dict) or set(phrases)-set(ACTIONS):raise ValueError('Nieznana czynność komendy.')
  clean={};seen={}
  for action,entries in phrases.items():
   if not isinstance(entries,list) or len(entries)>40:raise ValueError('Maksymalnie 40 własnych komend dla czynności.')
   clean[action]=[]
   for phrase in entries:
    if not isinstance(phrase,str) or not 1<=len(phrase.strip())<=160 or any(ord(c)<32 for c in phrase):raise ValueError('Nieprawidłowa fraza komendy.')
    phrase=phrase.strip();slots=re.findall(r'\{([^{}]*)\}',phrase)
    allowed={'duration','name'} if action=='timer_create' else {'name'} if action=='timer_cancel' else set()
    if set(slots)-allowed or any(slots.count(s)>1 for s in slots) or re.search(r'[{}]',re.sub(r'\{[^{}]*\}','',phrase)):raise ValueError('Nieprawidłowe pola szablonu komendy.')
    if action=='timer_create' and 'duration' not in slots:raise ValueError('Komenda tworzenia timera wymaga {duration}.')
    if not normalize(phrase.split('{',1)[0]):raise ValueError('Komenda wymaga stałych słów przed polem szablonu.')
    key=normalize(phrase.replace('{duration}',' durationplaceholder ').replace('{name}',' nameplaceholder '))
    if not key:raise ValueError('Pusta komenda po normalizacji.')
    previous=seen.get(key)
    if previous and previous!=action and {previous,action}!={'conversation_end','timer_stop'}:raise ValueError('Ta sama fraza nie może uruchamiać różnych czynności.')
    seen[key]=action
    if phrase not in clean[action]:clean[action].append(phrase)
    total+=len(phrase)
  if not isinstance(units,dict) or set(units)-{'seconds','minutes','hours'}:raise ValueError('Nieprawidłowe jednostki timera.')
  clean_units={}
  for unit,entries in units.items():
   if not isinstance(entries,list) or len(entries)>20 or any(not isinstance(x,str) or not 1<=len(x)<=40 or any(ord(c)<32 for c in x) or len(normalize(x).split())!=1 for x in entries):raise ValueError('Jednostka czasu musi być pojedynczym słowem.')
   clean_units[unit]=list(dict.fromkeys(entries));total+=sum(map(len,entries))
  if not isinstance(numbers,dict) or len(numbers)>60:raise ValueError('Nieprawidłowe własne liczebniki.')
  clean_numbers={}
  for word,number in numbers.items():
   if not isinstance(word,str) or not 1<=len(word)<=40 or any(ord(c)<32 for c in word) or len(normalize(word).split())!=1 or type(number) is not int or not 1<=number<=86400:raise ValueError('Liczebnik wymaga słowa i liczby od 1 do 86400.')
   folded=normalize(word)
   if folded in clean_numbers and clean_numbers[folded]!=number:raise ValueError('Sprzeczne własne liczebniki.')
   clean_numbers[folded]=number;total+=len(word)
  unit_map={}
  for unit,entries in clean_units.items():
   for word in entries:
    key=normalize(word)
    if key in unit_map and unit_map[key]!=unit:raise ValueError('Ta sama jednostka ma różne znaczenia.')
    unit_map[key]=unit
  from mini_timers import UNITS as polish_units,NUMBERS as polish_numbers
  from timer_language_commands import UNITS as other_units,NUMBERS as other_numbers
  built_units={**other_units,**polish_units};built_numbers={**other_numbers,**polish_numbers}
  scales={'seconds':1,'minutes':60,'hours':3600};separators={'i','and','und','et','y','e','en'}
  for word,unit in unit_map.items():
   if not word.isalpha() or word in separators or word in clean_numbers or word in built_numbers or word in built_units and built_units[word]!=scales[unit]:raise ValueError('Własna jednostka koliduje z istniejącym znaczeniem.')
  for word,number in clean_numbers.items():
   if not word.isalpha() or word in separators or word in built_units or word in built_numbers and built_numbers[word]!=number:raise ValueError('Własny liczebnik koliduje z istniejącym znaczeniem.')
  for action,entries in clean.items():
   for phrase in entries:
    for other,others in clean.items():
     if other==action or {other,action}=={'conversation_end','timer_stop'}:continue
     if any('{' not in x and _template(phrase).fullmatch(normalize(x)) for x in others):raise ValueError('Własne komendy mają nakładające się znaczenia.')
  if enabled:
   base='pl' if language=='pl' else 'en'
   for action,entries in clean.items():
    for phrase in entries:
     for other,defaults in DEFAULTS[base].items():
      if other==action or other in replaced or {other,action}=={'conversation_end','timer_stop'}:continue
      if any('{' not in x and _template(phrase).fullmatch(normalize(x)) for x in defaults):raise ValueError('Własna fraza koliduje z inną komendą domyślną.')
  result[language]={'use_defaults':enabled,'phrases':clean,'units':clean_units,'numbers':clean_numbers,'replace_actions':list(dict.fromkeys(replaced)),'replace_units':list(dict.fromkeys(replaced_units)),'replace_numbers':item.get('replace_numbers',False)}
 if total>24000:raise ValueError('Własne komendy przekraczają limit 24000 znaków.')
 return result


def default_time_data(language):
 from mini_timers import UNITS as polish_units,NUMBERS as polish_numbers
 from timer_language_commands import WORDS
 if language=='pl':
  pretty={'sekunde':'sekundę','minute':'minutę','godzine':'godzinę'}
  units={key:[pretty.get(word,word) for word,value in polish_units.items() if value==scale] for key,scale in (('seconds',1),('minutes',60),('hours',3600))}
  numbers=dict(polish_numbers)
 else:
  units={'seconds':['second','seconds'],'minutes':['minute','minutes'],'hours':['hour','hours']}
  numbers={word:i for i,word in enumerate(WORDS['en'].split(),1)}
  numbers.update(a=1,an=1,thirty=30,forty=40,fifty=50,sixty=60)
 return units,numbers


def profile(settings):
 language=settings.get('whisper_language','en')
 if not isinstance(language,str):language='en'
 language=language.lower().replace('_','-').split('-')[0]
 base='pl' if language=='pl' else 'en'
 selected=copy.deepcopy(settings.get('voice_command_profiles',{}).get(language,{}))
 enabled=selected.get('use_defaults',True);defaults=copy.deepcopy(DEFAULTS[base]);custom=selected.get('phrases',{});replaced=list(selected.get('replace_actions',[]))
 # Preserve actual user edits from the older conversation-ending form.
 legacy=settings.get('conversation_end_phrases',[])
 if legacy:
  from speech_languages import PROFILES
  known=[DEFAULT_PHRASES,*[p['end_phrases'] for p in PROFILES.values()]]
  if 'conversation_end' not in custom and {normalize(x) for x in legacy} not in [{normalize(x) for x in rows} for rows in known]:
   custom['conversation_end']=list(legacy);replaced.append('conversation_end')
 phrases={key:list(dict.fromkeys((defaults[key] if enabled and key not in replaced else [])+custom.get(key,[]))) for key in ACTIONS}
 default_units,default_numbers=default_time_data(base)
 units={key:list(dict.fromkeys(([] if key in selected.get('replace_units',[]) else defaults)+selected.get('units',{}).get(key,[]))) for key,defaults in default_units.items()}
 numbers={**({} if selected.get('replace_numbers') else default_numbers),**selected.get('numbers',{})}
 return {'language':language,'base_language':base,'use_defaults':enabled,'custom':custom,'replace_actions':replaced,'units':units,'numbers':numbers,'default_units':default_units,'default_numbers':default_numbers,'phrases':phrases,'defaults':defaults}


def for_root(root):
 from speech_preferences import load
 return profile(load(root,resolve_commands=False))


def matches(root,action,text):
 from conversation_end import matches as full_match
 return full_match(text,for_root(root)['phrases'][action])


@lru_cache(maxsize=512)
def _template(phrase):
 tokens=[]
 for part in re.split(r'(\{duration\}|\{name\})',phrase):
  if part in ('{duration}','{name}'):tokens.append('(?P<'+part[1:-1]+'>.+?)')
  else:tokens.extend(re.escape(word) for word in normalize(part).split())
 return re.compile('^'+' '.join(tokens)+'$')


def timer_alias(text,current):
 text=normalize(text)
 if not text or len(text)>500:return None
 for action in ('timer_cancel_all','timer_list','timer_silence','timer_create','timer_cancel'):
  # Built-in grammar is handled separately; these are literal user additions.
  for phrase in current['custom'].get(action,[]):
   found=_template(phrase).fullmatch(text)
   if found is None:continue
   groups=found.groupdict();name=groups.get('name','')
   if len(name)>60:return None
   if action=='timer_create':
    seconds=duration(groups['duration'],current)
    return ('create',{'seconds':seconds,'name':name}) if seconds else ('invalid',{})
   if action=='timer_cancel':return 'cancel',{'name':name}
   return action.removeprefix('timer_'),{}
 return None


def duration(text,current):
 units={};numbers=current.get('numbers',{})
 for key,scale in (('seconds',1),('minutes',60),('hours',3600)):
  for word in current.get('units',{}).get(key,[]):units[normalize(word)]=scale
 pending=[];total=0;seen=False
 for word in normalize(text).split():
  if word in ('i','and','und','et','y','e','en') and not pending:continue
  if word in units:
   if not pending:count=1
   elif len(pending)==1:count=int(pending[0]) if pending[0].isdigit() and len(pending[0])<=6 else numbers.get(pending[0])
   elif len(pending)==2 and numbers.get(pending[0],0)>=20 and 0<numbers.get(pending[1],0)<10:count=numbers[pending[0]]+numbers[pending[1]]
   else:return None
   if count is None:return None
   total+=count*units[word];pending=[];seen=True
  else:pending.append(word)
 return total if seen and not pending and 1<=total<=86400 else None
