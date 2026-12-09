"""Conservative countdown grammar for the supported speech languages.

Only explicit set/cancel/list commands match. Negated and descriptive requests
never create or cancel timers. Names are returned as data, not instructions.
"""
import re
from conversation_end import normalize

WORDS={
 'en':'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty',
 'de':'eins zwei drei vier funf sechs sieben acht neun zehn elf zwolf dreizehn vierzehn funfzehn sechzehn siebzehn achtzehn neunzehn zwanzig',
 'fr':'un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dixsept dixhuit dixneuf vingt',
 'es':'uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho diecinueve veinte',
 'it':'uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici diciassette diciotto diciannove venti',
 'nl':'een twee drie vier vijf zes zeven acht negen tien elf twaalf dertien veertien vijftien zestien zeventien achttien negentien twintig'}
NUMBERS={word:i for words in WORDS.values() for i,word in enumerate(words.split(),1)}
NUMBERS.update(a=1,an=1,eine=1,einen=1,einer=1,ein=1,une=1,una=1,um=1,
 thirty=30,forty=40,fifty=50,sixty=60,dreissig=30,vierzig=40,funfzig=50,sechzig=60,
 trente=30,quarante=40,cinquante=50,soixante=60,treinta=30,cuarenta=40,cincuenta=50,sesenta=60,
 trenta=30,quaranta=40,cinquanta=50,sessanta=60,dertig=30,veertig=40,vijftig=50,zestig=60)
UNITS={}
for scale,words in ((1,'second seconds sekunde sekunden seconde secondes segundo segundos secondo secondi seconden'),
 (60,'minute minutes minuten minuto minutos minuti minuut'),(3600,'hour hours stunde stunden heure heures hora horas ora ore uur uren')):
 UNITS.update({word:scale for word in words.split()})


def number(words):
 if len(words)==1:return int(words[0]) if words[0].isdigit() and len(words[0])<=6 else NUMBERS.get(words[0])
 if len(words)==2 and NUMBERS.get(words[0],0)>=20 and 0<NUMBERS.get(words[1],0)<10:return NUMBERS[words[0]]+NUMBERS[words[1]]
 return None


def duration(text):
 words=normalize(text).split();pending=[];total=0;seen=False
 for word in words:
  if word in ('and','und','et','y','e','en') and not pending:continue
  if word in UNITS:
   count=number(pending) if pending else 1
   if count is None:return None
   total+=count*UNITS[word];pending=[];seen=True
  else:pending.append(word)
 return total if seen and not pending and 1<=total<=86400 else None

PATTERNS=(
 (r'(?:set|start) (?:a |the )?timer(?: for)?(?: (.*))?',r'(?:cancel|stop|delete|turn off) (?:the |a )?timer(?: (.*))?',('cancel all timers','delete all timers'),('list timers','show timers','how much time is left','how much time is left on the timer')),
 (r'(?:stelle|stell|setze|starte) (?:einen |den )?timer(?: auf| fur)?(?: (.*))?',r'(?:stoppe|stop|beende|losche) (?:den |einen )?timer(?: (.*))?',('alle timer loschen','stoppe alle timer','losche alle timer'),('zeige timer','wie viel zeit bleibt','wie lange noch')),
 (r'(?:mets|met|regle|demarre) (?:un |le )?minuteur(?: pour| de)?(?: (.*))?',r'(?:annule|arrete|supprime) (?:le |un )?minuteur(?: (.*))?',('annule tous les minuteurs',),('combien de temps reste t il','liste les minuteurs')),
 (r'(?:pon|configura|inicia) (?:un |el )?temporizador(?: para| de)?(?: (.*))?',r'(?:cancela|deten|para|apaga) (?:el |un )?temporizador(?: (.*))?',('cancela todos los temporizadores',),('cuanto tiempo queda','muestra los temporizadores')),
 (r'(?:imposta|avvia|metti) (?:un |il )?timer(?: per| di)?(?: (.*))?',r'(?:annulla|ferma|spegni) (?:il |un )?timer(?: (.*))?',('annulla tutti i timer',),('quanto tempo rimane','mostra i timer')),
 (r'(?:zet|start|stel) (?:een |de )?(?:timer|afteltimer)(?: voor| op)?(?: (.*))?',r'(?:annuleer|stop|verwijder) (?:de |een )?(?:timer|afteltimer)(?: (.*))?',('annuleer alle timers','stop alle timers'),('hoeveel tijd is er over','toon timers')),
)


def parse(text,language=None,duration_parser=None):
 text=normalize(text)
 # Keep generic "stop" in the owner's due-only native path.
 for create,cancel,all_commands,list_commands in (PATTERNS[:1] if language=='en' else PATTERNS):
  if text in all_commands:return 'cancel_all',{}
  if text in list_commands:return 'list',{}
  match=re.fullmatch(create,text)
  if match:
   tail=match[1] or '';name=''
   for marker in (' named ',' called ',' namens ',' appele ',' llamado ',' chiamato ',' genaamd '):
    if marker in tail:tail,name=tail.split(marker,1);break
   seconds=(duration_parser or duration)(tail)
   return ('create',{'seconds':seconds,'name':name}) if seconds and len(name)<=60 else ('invalid',{})
  match=re.fullmatch(cancel,text)
  if match:
   name=match[1] or ''
   # Reject trailing procedural/descriptive clauses instead of broad matches.
   if len(name)>60 or re.search(r'\b(?:and|then|but|und|nicht|not|dont|pas)\b',name):return None
   return 'cancel',{'name':name}
 return None
