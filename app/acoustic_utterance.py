"""Shared acoustic observation for wake and follow-up turns. Never suppresses audio.

Descriptors contain quantized changes of spectral shape and energy, not PCM.
Receiver timestamps only bound the search; alignment uses the audio features.
"""
import json,logging,math,queue,re,sqlite3,threading,time,uuid
import numpy as np
from panel_data import read_json
from speaker_arbitration import db_path,shared_app

HOP=640
MAX_FRAMES=150
SCHEMA='''CREATE TABLE IF NOT EXISTS acoustic_turns (
 token TEXT PRIMARY KEY, speaker TEXT, created REAL, started REAL,
 finished REAL, source TEXT, descriptor TEXT);
 CREATE TABLE IF NOT EXISTS acoustic_observations (
 left_token TEXT, right_token TEXT, created REAL, metrics TEXT,
 PRIMARY KEY(left_token,right_token));'''

def describe(activity,details=None):
    details={} if details is None else details
    def reject(reason):
        details['status']=reason
        return None
    start=getattr(activity,'first_speech_start',None)
    end=getattr(activity,'last_speech_end',0)
    if type(start) is not int or type(end) is not int:return reject('no_vad')
    details['speech_ms']=round(max(0,end-start)/16,1)
    if end-start<12800:return reject('short_speech')
    pcm=np.concatenate(activity.chunks)[start:min(end,start+HOP*MAX_FRAMES+512)]
    if not np.all(np.isfinite(pcm)):return reject('nonfinite')
    n=min(MAX_FRAMES,1+(len(pcm)-512)//HOP)
    if n<20:return reject('short_audio')
    frames=np.stack([pcm[i*HOP:i*HOP+512] for i in range(n)])
    energy=10*np.log10(np.maximum(np.mean(frames*frames,axis=1),1e-12))
    if float(np.std(energy))<1.5:return reject('flat_energy')
    spectrum=np.abs(np.fft.rfft(frames*np.hanning(512),axis=1))**2
    frequencies=np.fft.rfftfreq(512,1/16000)
    edges=(150,250,400,630,1000,1600,2500,4000,6000,7900)
    bands=np.stack([np.mean(spectrum[:,(frequencies>=lo)&(frequencies<hi)],axis=1)
                    for lo,hi in zip(edges,edges[1:])],axis=1)
    bands=10*np.log10(np.maximum(bands,1e-12))
    # Remove per-frame gain (including AGC) and constant microphone frequency
    # response. Dynamic differences still require real-device validation.
    bands-=bands.mean(axis=1,keepdims=True)
    bands-=bands.mean(axis=0,keepdims=True)
    if float(np.std(bands))<.5:return reject('flat_spectrum')
    bands/=np.maximum(bands.std(axis=0,keepdims=True),2.)
    energy=(energy-energy.mean())/max(float(energy.std()),1.)
    quantize=lambda values:np.clip(np.rint(values*12),-48,48).astype('int8').tolist()
    details['status']='ok'
    return {'version':1,'status':'ok','hop_ms':40,'bands':quantize(bands),'energy':quantize(energy),
            'speech_ms':round((end-start)/16,1),'clipped':end-start>HOP*MAX_FRAMES}

def correlate(left,right):
    if not left or not right or left.get('version')!=1 or right.get('version')!=1:return None
    a=np.asarray(left['bands'],dtype='float32');b=np.asarray(right['bands'],dtype='float32')
    ea=np.asarray(left['energy'],dtype='float32');eb=np.asarray(right['energy'],dtype='float32')
    if a.ndim!=2 or b.ndim!=2 or a.shape[1:]!=(9,) or b.shape[1:]!=(9,):return None
    if not 20<=len(a)<=MAX_FRAMES or not 20<=len(b)<=MAX_FRAMES or len(ea)!=len(a) or len(eb)!=len(b):return None
    def correlation(x,y):
        x=x-x.mean(axis=0);y=y-y.mean(axis=0)
        denominator=float(np.linalg.norm(x)*np.linalg.norm(y))
        return float(np.sum(x*y))/denominator if denominator>1e-6 else 0.
    best=None
    for lag in range(-25,26):
        i=max(0,lag);j=max(0,-lag);n=min(len(a)-i,len(b)-j)
        if n<max(20,math.ceil(.65*min(len(a),len(b)))):continue
        spectral=correlation(a[i:i+n],b[j:j+n])
        energy=correlation(ea[i:i+n],eb[j:j+n])
        score=.75*spectral+.25*energy
        result={'policy_version':2,'spectral_threshold':.65,'energy_threshold':.90,
                'spectral_score':round(spectral,4),'energy_score':round(energy,4),
                'score':round(score,4),'overlap_ms':n*40,'alignment_ms':lag*40,
                'verdict':'candidate' if spectral>=.65 and energy>=.90 else 'different'}
        if best is None or result['score']>best['score']:best=result
    return best

class Store:
    def __init__(self,path):self.path=path
    def record(self,event):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(self.path,timeout=.05) as db:
            db.executescript(SCHEMA);db.execute('BEGIN IMMEDIATE')
            descriptor=event.get('descriptor')
            previous=db.execute('SELECT finished,descriptor FROM acoustic_turns WHERE token=?',(event['token'],)).fetchone()
            if previous:
                prior=json.loads(previous[1]) if previous[1] else {}
                # Agent and transport have independent queues: a delayed online
                # update must not erase the more complete final VAD result.
                if prior.get('stage')=='final_vad' and (descriptor or {}).get('stage')!='final_vad':return
                if previous[0] is not None and event.get('finished') is None:return
            db.execute('INSERT INTO acoustic_turns VALUES (?,?,?,?,?,?,?) ON CONFLICT(token) DO UPDATE SET finished=excluded.finished,source=excluded.source,descriptor=excluded.descriptor',
                (event['token'],event['speaker'],event['created'],event['started'],event.get('finished'),event['source'],json.dumps(descriptor) if descriptor else None))
            cutoff=time.time()-600
            db.execute('DELETE FROM acoustic_turns WHERE created<? OR token NOT IN (SELECT token FROM acoustic_turns ORDER BY created DESC LIMIT 100)',(cutoff,))
            # Publish the turn promptly; expensive comparisons must not hold the
            # writer lock needed by live arbitration in other processes.
            db.commit()
            comparisons=[]
            if descriptor:
                others=db.execute('SELECT token,speaker,finished,descriptor FROM acoustic_turns WHERE speaker!=? AND finished BETWEEN ? AND ? AND descriptor IS NOT NULL ORDER BY created DESC LIMIT 30',
                    (event['speaker'],event['finished']-4,event['finished']+4)).fetchall()
                for token,speaker,finished,document in others:
                    result=correlate(json.loads(document),descriptor)
                    if result is None:continue
                    result['receiver_offset_ms']=round((event['finished']-finished)*1000,1)
                    comparisons.append((token,event['token'],time.time(),json.dumps(result)))
            db.executemany('INSERT OR REPLACE INTO acoustic_observations VALUES (?,?,?,?)',comparisons)
            db.execute('DELETE FROM acoustic_observations WHERE created<? OR rowid NOT IN (SELECT rowid FROM acoustic_observations ORDER BY created DESC LIMIT 200)',(cutoff,))

class Recorder:
    def __init__(self,path):
        self.store=Store(path);self.queue=queue.Queue(maxsize=32)
        threading.Thread(target=self.run,name='acoustic-observation',daemon=True).start()
    def submit(self,event):
        try:self.queue.put_nowait(event)
        except queue.Full:logging.debug('[acoustic-observation] bounded queue full')
    def run(self):
        while True:
            event=self.queue.get()
            try:self.store.record(event)
            except Exception:logging.debug('[acoustic-observation] observation unavailable',exc_info=True)
            finally:self.queue.task_done()

class Observer:
    def __init__(self,recorder,speaker,source,clock=time.monotonic):
        self.recorder=recorder;self.done=False;self.native_needed=True
        self.event={'token':uuid.uuid4().hex,'speaker':speaker,'created':time.time(),
                    'started':clock(),'source':source}
        recorder.submit(dict(self.event))
    def finish(self,activity,received_end,continuation):
        if self.done:return
        self.done=True
        details={'stage':'online'}
        descriptor=describe(activity,details) if activity is not None else None
        self.native_needed=continuation or descriptor is None
        self.recorder.submit({**self.event,'source':'continuation' if continuation else 'wake',
            'finished':received_end,'descriptor':{**(descriptor or {'version':0,'status':'no_decoder'}),**details}})
    def context(self):return {**self.event,'native_needed':self.native_needed}

_RECORDERS={};_LOCK=threading.Lock()
def _recorder(app,speaker):
    shared=shared_app(app);config=read_json(shared/'speaker_arbitration.json',{})
    if config.get('mode') not in ('active','shadow') or config.get('acoustic_observation',True) is False:return None
    if speaker!='primary' and not re.fullmatch('[a-f0-9]{16}',speaker):raise ValueError('Invalid speaker identity')
    path=db_path(app)
    with _LOCK:
        if path not in _RECORDERS:_RECORDERS[path]=Recorder(path)
        recorder=_RECORDERS[path]
    return recorder

def factory(app,speaker_id=None):
    speaker=speaker_id or 'primary';recorder=_recorder(app,speaker)
    return (lambda source:Observer(recorder,speaker,source)) if recorder else None

def observe_native(app,context,pcm,speech,received_end,continuation):
    """Reuse final VAD already computed by the agent; never run another model."""
    from types import SimpleNamespace
    from speaker_echo import identity
    if not isinstance(context,dict) or context.get('native_needed') is not True:return
    if not re.fullmatch('[a-f0-9]{32}',str(context.get('token',''))):return
    speaker=identity(app)
    if context.get('speaker')!=speaker:return
    if any(type(value) not in (int,float) or not math.isfinite(value)
           for value in (context.get('created'),context.get('started'),received_end)):return
    recorder=_recorder(app,speaker)
    if recorder is None:return
    details={'stage':'final_vad'}
    activity=SimpleNamespace(chunks=[pcm],first_speech_start=int(speech[0]['start']) if speech else None,
        last_speech_end=int(speech[-1]['end']) if speech else 0)
    descriptor=describe(activity,details)
    recorder.submit({'token':context['token'],'speaker':speaker,'created':context['created'],
        'started':context['started'],'finished':received_end,'source':'continuation' if continuation else 'wake',
        'descriptor':{**(descriptor or {'version':0}),**details}})

def snapshot(app):
    result={'mode':'observe','can_suppress':False,'turns':[],'comparisons':[]}
    path=db_path(app)
    if not path.exists():return result
    try:
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.05) as db:
            for token,speaker,created,finished,source,document in db.execute('SELECT token,speaker,created,finished,source,descriptor FROM acoustic_turns WHERE created>? ORDER BY created DESC LIMIT 30',(time.time()-600,)):
                descriptor=json.loads(document) if document else None
                result['turns'].append({'token':token,'speaker':speaker,'created':created,'finished':finished,'source':source,
                    'frames':len(descriptor.get('energy',[])) if descriptor else 0,
                    'status':descriptor.get('status','unknown') if descriptor else 'unknown',
                    'stage':descriptor.get('stage','unknown') if descriptor else 'unknown'})
            for left,right,created,document in db.execute('SELECT left_token,right_token,created,metrics FROM acoustic_observations WHERE created>? ORDER BY created DESC LIMIT 60',(time.time()-600,)):
                result['comparisons'].append({'left':left,'right':right,'created':created,**json.loads(document)})
    except sqlite3.Error:result['unavailable']=True
    return result
