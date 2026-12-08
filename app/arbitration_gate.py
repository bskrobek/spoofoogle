"""Active gate runs once in the question worker, never blocks audio reception."""
import json,logging,math,sqlite3,time
from pathlib import Path
import numpy as np
from panel_data import read_json
from speaker_arbitration import db_path,shared_app

def signature(activity,now):
    start=getattr(activity,'first_speech_start',None)
    if not isinstance(start,int) or not isinstance(activity.samples,int):return None
    end=min(activity.samples,getattr(activity,'last_speech_end',0),start+32000)
    if end-start<12800:return None
    # Only a normalized 20 ms energy envelope is retained, no PCM or speech text.
    pcm=np.concatenate(activity.chunks)[start:end]
    n=len(pcm)//320
    frames=pcm[:n*320].reshape(n,320)
    levels=10*np.log10(np.maximum(np.mean(frames*frames,axis=1),1e-12))
    deviation=float(np.std(levels))
    if not math.isfinite(deviation) or deviation<1.5:return None  # Flat noise is not a useful utterance signature.
    values=np.clip(np.rint((levels-np.mean(levels))/deviation*16),-64,64).astype('int8').tolist()
    return {'origin':round(now-activity.samples/16000+start/16000,4),'values':values}

def similar(a,b):
    if not a or not b or abs(a['origin']-b['origin'])>.35:return False
    x=a.get('values',[]);y=b.get('values',[])
    # Conservative prefix alignment, allowing VAD boundaries to differ by <=160 ms.
    for lag in range(-8,9):
        left=x[max(0,lag):];right=y[max(0,-lag):];n=min(len(left),len(right))
        if n<40:continue
        xx=np.asarray(left[:n],dtype='float32');yy=np.asarray(right[:n],dtype='float32')
        xx-=xx.mean();yy-=yy.mean();den=float(np.linalg.norm(xx)*np.linalg.norm(yy))
        if den>1e-6 and float(np.dot(xx,yy))/den>=.94:return True
    return False

def decide(app,token,speaker,started,own_signature=None):
    allow={'action':'allow','reason':'no_confirmed_selection'}
    if app is None or read_json(shared_app(app)/'speaker_arbitration.json',{}).get('mode')!='active':
        return {'action':'allow','reason':'observation_mode'}
    path=db_path(app)
    try:
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.01) as db:
            records=db.execute('SELECT token,created,members,winner,reason FROM decisions ORDER BY created DESC LIMIT 100').fetchall()
            signatures={t:json.loads(document) for t,document in db.execute('SELECT token,signature FROM acoustic_signatures WHERE created>?',(time.time()-30,))}
        own=None
        for key,created,document,winner,reason in records:
            members=json.loads(document)
            if any(m['token']==token for m in members):own=(key,members,winner,reason)
            original=[m for m in members if not m.get('excluded_from_decision')]
            if not winner or not original or any(m.get('observer_version',0)<8 for m in original):continue
            if any(m['token']==token for m in members) and winner!=speaker:
                return {'action':'suppress','reason':'selected_other_speaker','winner':winner,'decision_id':key}
        # A late single-device election must not override an earlier matching utterance.
        if own_signature:
            matches=[]
            for key,created,document,winner,reason in records:
                members=json.loads(document)
                if not winner or winner==speaker or not members or any(m.get('observer_version',0)<8 for m in members if not m.get('excluded_from_decision')):continue
                first=min(m['audio_started_mono'] for m in members)
                if not 0<started-first<=2:continue
                winner_member=next((m for m in members if m['speaker_id']==winner and not m.get('excluded_from_decision')),None)
                if winner_member and similar(own_signature,signatures.get(winner_member['token'])):
                    matches.append((key,winner))
            if len(matches)==1:
                return {'action':'suppress','reason':'late_matching_utterance','decision_id':matches[0][0],'winner':matches[0][1]}
        if own and own[2]==speaker:return {'action':'allow','reason':'selected_speaker','winner':speaker,'decision_id':own[0]}
        return allow
    except (sqlite3.Error,OSError,ValueError,KeyError,TypeError):
        return {'action':'allow','reason':'coordinator_unavailable'}

def report_suppression(app,speaker,verdict,stream,capture_seconds):
    from privacy import metric
    shared=shared_app(app)
    target=shared if speaker=='primary' else shared.parent/'runtime/device_agents'/speaker/'app'
    if not target.is_dir():return
    metric(target,'native',{'started':time.time(),'stream':stream,'delivery':'quiet_end',
        'quiet_end_reason':'speaker arbitration lost','arbitration_winner':verdict['winner'],
        'arbitration_reason':verdict['reason'],'capture_seconds':capture_seconds,
        'times_seconds':{},'elapsed_seconds':0,'continuation':False})

def save_mode(app,mode,expected):
    if mode not in ('active','shadow','off') or expected not in ('active','shadow','off'):
        raise ValueError('Nieprawidłowy tryb wyboru głośnika.')
    from speaker_settings import config_lock
    from panel_data import atomic_json
    shared=shared_app(app)
    with config_lock(shared):
        path=shared/'speaker_arbitration.json';current=read_json(path,{})
        if current.get('mode','off')!=expected:raise ValueError('Tryb zmienił się. Odśwież panel.')
        current['mode']=mode;atomic_json(path,current)
        if read_json(path,{}).get('mode')!=mode:raise RuntimeError('Nie potwierdzono zapisu trybu.')
    return {'mode':mode}

class ArbitrationLost(Exception):pass

def recheck(app,context):
    if not isinstance(context,dict) or not isinstance(context.get('token'),str) or not isinstance(context.get('speaker'),str) or not isinstance(context.get('started'),(float,int)):
        return {'action':'allow','reason':'no_arbitration_context'}
    return decide(app,context['token'],context['speaker'],context['started'],context.get('signature'))
