"""Atomic cross-speaker deduplication before AI/actions, including follow-up turns.

Only bounded hashes and speech times are retained; no transcript or PCM.
This supplements acoustic selection; it does not estimate the nearest speaker.
"""
import hashlib,json,math,sqlite3,time
from speaker_arbitration import db_path,shared_app
from panel_data import read_json
from speaker_echo import words,identity

SCHEMA='''CREATE TABLE IF NOT EXISTS utterance_claims (
 token TEXT PRIMARY KEY, speaker TEXT, created REAL, speech_start REAL,
 speech_end REAL, fingerprints TEXT)'''

def fingerprint(text):
    tokens=words(str(text).translate(str.maketrans('łŁ','lL')))
    if not tokens or len(tokens)>=128:return None  # Never match a truncated prefix.
    digest=lambda value:hashlib.blake2b(value.encode(),digest_size=16).hexdigest()
    return {'whole':digest(' '.join(tokens)),'count':len(tokens)}

def matching(a,b):
    # Do not fuzzy-match commands: a changed negation or number can change an
    # action even when almost all other words are identical.
    return a['whole']==b['whole']

def overlapping(a,b,c,d,short=False):
    # Receiver buffering/VAD may shift timestamps; require both aligned onsets
    # and substantial real overlap, never merely "another speaker is busy".
    tolerance=.35 if short else 1.2
    return (abs(a-c)<=tolerance and abs(b-d)<=1.2
            and max(0,min(b,d)-max(a,c))>=.5*min(b-a,d-c))

def claim(app,token,text,speech_start,speech_end,now=None):
    allow={'action':'allow','reason':'no_duplicate_utterance'}
    if read_json(shared_app(app)/'speaker_arbitration.json',{}).get('mode')!='active':return allow
    if (not isinstance(token,str) or not token or len(token)>100
        or any(type(value) not in (int,float) or not math.isfinite(value) for value in (speech_start,speech_end))
        or not 0<speech_end-speech_start<=30):return allow
    value=fingerprint(text)
    if value is None:return allow
    now=time.time() if now is None else now
    speaker=identity(app);path=db_path(app)
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(path,timeout=.2) as db:
            db.execute(SCHEMA);db.execute('BEGIN IMMEDIATE')
            rows=db.execute('SELECT token,speaker,speech_start,speech_end,fingerprints FROM utterance_claims WHERE created>? ORDER BY created,token',(now-90,)).fetchall()
            own=[]
            for key,other,start,end,document in rows:
                previous=json.loads(document)
                if key==token:
                    own=previous;continue
                if other==speaker:continue
                if overlapping(speech_start,speech_end,start,end,min(value['count'],min(v['count'] for v in previous))<3) and any(matching(value,v) for v in previous):
                    return {'action':'suppress','reason':'duplicate_recognized_utterance','winner':other}
            if value not in own:own.append(value)
            db.execute('INSERT INTO utterance_claims VALUES (?,?,?,?,?,?) ON CONFLICT(token) DO UPDATE SET fingerprints=excluded.fingerprints',
                       (token,speaker,now,speech_start,speech_end,json.dumps(own[-2:])))
            db.execute('DELETE FROM utterance_claims WHERE created<? OR token NOT IN (SELECT token FROM utterance_claims ORDER BY created DESC LIMIT 600)',(now-120,))
        return {'action':'allow','reason':'utterance_claimed'}
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError):
        return {'action':'allow','reason':'utterance_coordinator_unavailable'}
