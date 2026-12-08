"""Conservative cross-speaker text/time echo guard; stores hashes, never reply text/audio."""
import hashlib,re,sqlite3,time,unicodedata,wave,uuid
from pathlib import Path
from panel_data import read_json
from speaker_arbitration import shared_app,db_path,_REPORTERS,_LOCK,Reporter

class AssistantEcho(Exception):pass

def words(text):
    text=unicodedata.normalize('NFKD',str(text).lower())
    return re.findall(r'[a-z0-9]+',''.join(c for c in text if not unicodedata.combining(c)))[:128]

def hashes(tokens):
    return {hashlib.blake2b(' '.join(tokens[i:i+n]).encode(),digest_size=16).hexdigest()
            for n in (2,3,4,5) for i in range(len(tokens)-n+1)}

def identity(app):
    app=Path(app)
    return app.parent.name if app.parent.parent.name in ('device_agents','device_checks') else 'primary'

def enabled(app):return read_json(shared_app(app)/'speaker_arbitration.json',{}).get('echo_guard') is True

def remember(app,text,wav_path,now=None):
    if not enabled(app):return
    with wave.open(str(wav_path),'rb') as wav:duration=wav.getnframes()/wav.getframerate()
    remember_duration(app,text,duration,now)

def remember_duration(app,text,duration,now=None):
    if not enabled(app):return
    tokens=words(text)
    if len(tokens)<2:return
    if not 0<duration<=180:return
    path=db_path(app)
    with _LOCK:
        if path not in _REPORTERS:_REPORTERS[path]=Reporter(path)
        reporter=_REPORTERS[path]
    now=time.time() if now is None else now
    reporter.submit({'kind':'playback','token':uuid.uuid4().hex,'speaker_id':identity(app),
                     'created':now,'until':now+duration,'hashes':sorted(hashes(tokens))})

def match(app,text,*,continuation,speech_start,speech_end):
    if not continuation or not enabled(app):return None
    tokens=words(text)
    if len(tokens)<2:return None
    path=db_path(app)
    if not path.exists():return None
    try:
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.01) as db:
            rows=db.execute('SELECT speaker,created,until,hashes FROM playback_fingerprints WHERE created<=? AND until>=? ORDER BY created DESC LIMIT 50',
                            (speech_end+.25,speech_start-1.0)).fetchall()
        for speaker,created,until,document in rows:
            if speaker==identity(app):continue
            known=set(__import__('json').loads(document))
            if len(tokens)<=5:
                matched=hashlib.blake2b(' '.join(tokens).encode(),digest_size=16).hexdigest() in known
            else:
                pairs=[hashlib.blake2b(' '.join(tokens[i:i+2]).encode(),digest_size=16).hexdigest() for i in range(len(tokens)-1)]
                matched=sum(p in known for p in pairs)/len(pairs)>=.9
            if matched:return {'source_speaker_id':speaker,'match':'text_and_playback_time'}
    except (sqlite3.Error,OSError,ValueError):return None
    return None
