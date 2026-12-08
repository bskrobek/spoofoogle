"""Bounded asynchronous selection; active gate runs before STT in the question worker."""
import json,logging,math,queue,re,sqlite3,threading,time,uuid
from pathlib import Path
from panel_data import read_json

WINDOW=.250
LATE_WINDOW=.650
MAX_WAIT=3.0
GRACE=.120
REFINE=.250
UNCONFIRMED_PEER_GRACE=.550
SAMPLE_BALANCE_GRACE=.300
SCHEMA='''CREATE TABLE IF NOT EXISTS candidates (
 token TEXT PRIMARY KEY, speaker TEXT, started REAL, created REAL, metrics TEXT);
 CREATE TABLE IF NOT EXISTS decisions (
 token TEXT PRIMARY KEY, created REAL, members TEXT, winner TEXT, elapsed REAL, reason TEXT);
 CREATE TABLE IF NOT EXISTS voice_evidence (token TEXT PRIMARY KEY, created REAL, first_voice_ms REAL);
 CREATE TABLE IF NOT EXISTS capture_evidence (token TEXT PRIMARY KEY, created REAL, metadata TEXT);
 CREATE TABLE IF NOT EXISTS playback_fingerprints (token TEXT PRIMARY KEY, speaker TEXT, created REAL, until REAL, hashes TEXT);
 CREATE TABLE IF NOT EXISTS refinements (token TEXT PRIMARY KEY, created REAL, began REAL, until REAL);
 CREATE TABLE IF NOT EXISTS acoustic_signatures (token TEXT PRIMARY KEY, created REAL, signature TEXT);
 CREATE TABLE IF NOT EXISTS comparison_waits (token TEXT PRIMARY KEY, created REAL, began REAL, until REAL);'''

def shared_app(app):
    return (Path(app)/'linux_network.json').resolve().parent

def db_path(app):return shared_app(app).parent/'runtime/speaker_arbitration.sqlite3'

def score(m):
    if not m.get('voiced') or m.get('snr_db') is None or m.get('voice_ms',0)<100:
        return None
    return round(m['snr_db'] + 4*(m.get('continuity',0)-1) - 20*m.get('clipping',0),3)

def speech_level(m):
    level=m.get('level_db');gain=m.get('microphone_gain_db',0)
    if isinstance(level,bool) or not isinstance(level,(int,float)) or not math.isfinite(level):return None
    if isinstance(gain,bool) or not isinstance(gain,(int,float)) or not math.isfinite(gain) or abs(gain)>20:gain=0
    return level-gain

def rank_candidates(members):
    """Resolve clear level disagreements between intelligible signals.

    SNR measures intelligibility, not distance. Once both signals have 15 dB
    SNR, a >=3 dB speech-level advantage can override quieter room noise.
    Static microphone gain may be calibrated; firmware AGC is not inferred.
    """
    order=lambda pair:(-pair[0],pair[1]['speaker_id'])
    ranked=sorted([(score(m),m) for m in members if score(m) is not None],key=order)
    if len(ranked)<2:return ranked,'signal_quality'
    best=ranked[0][1]
    usable=[m for _,m in ranked if m.get('snr_db',-100)>=15 and m.get('clipping',1)<=.05
            and m.get('continuity',0)>=.8 and speech_level(m) is not None]
    if best not in usable:return ranked,'signal_quality'
    loudest=max(usable,key=speech_level)
    if speech_level(loudest)-speech_level(best)<3:return ranked,'signal_quality'
    ranked=sorted([(round(speech_level(m)+15+4*(m.get('continuity',0)-1)
                    -20*m.get('clipping',0),3),m) for m in usable],key=order)
    return ranked,'speech_level'

def stable_margin(ranked):
    if len(ranked)<2:return False
    best,second=ranked[0][1],ranked[1][1]
    if ranked[0][0]-ranked[1][0]<2:return False
    if any(m.get('voice_ms',0)<300 or len(m.get('block_snrs',[]))<3 or m.get('continuity',0)<.8 or m.get('clipping',0)>.05 for m in (best,second)):return False
    # Three distinct 100 ms sample windows, never three polls of the same data.
    return all(a-b>=1 for a,b in zip(best['block_snrs'][:3],second['block_snrs'][:3]))

class Store:
    def __init__(self,path):self.path=Path(path)
    def update(self,rows,now=None):
        now=time.monotonic() if now is None else now
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(self.path,timeout=.01) as db:
            db.executescript(SCHEMA)
            db.execute('BEGIN IMMEDIATE')
            decided=set()
            for record in db.execute('SELECT members FROM decisions'):
                decided.update(m['token'] for m in json.loads(record[0]))
            closed=list(db.execute('SELECT token,created,members FROM decisions'))
            for row in rows:
                if row.get('kind')=='signature':
                    db.execute('INSERT OR REPLACE INTO acoustic_signatures VALUES (?,?,?)',(row['token'],row['created'],json.dumps(row['signature'])))
                    continue
                if row.get('kind')=='playback':
                    db.execute('INSERT OR REPLACE INTO playback_fingerprints VALUES (?,?,?,?,?)',(row['token'],row['speaker_id'],row['created'],row['until'],json.dumps(row['hashes'])))
                    continue
                if row.get('kind')=='capture':
                    db.execute('INSERT OR REPLACE INTO capture_evidence VALUES (?,?,?)',(row['token'],row['created'],json.dumps(row['metadata'])))
                    continue
                if row.get('kind')=='voice':
                    db.execute('INSERT OR IGNORE INTO voice_evidence VALUES (?,?,?)',(row['token'],row['created'],row['first_voice_ms']))
                    continue
                if row['token'] in decided:continue
                matches=[]
                for decision_token,created,document in closed:
                    previous=json.loads(document)
                    if not previous or min(m.get('observer_version',0) for m in previous)<4:continue
                    start=min(m['audio_started_mono'] for m in previous)
                    if 0<=row['started']-start<=LATE_WINDOW and row['speaker_id'] not in {m['speaker_id'] for m in previous}:
                        matches.append((decision_token,previous))
                if len(matches)==1:
                    decision_token,previous=matches[0]
                    previous.append({'token':row['token'],'speaker_id':row['speaker_id'],'audio_started_mono':row['started'],**row['metrics'],'late_arrival':True,'excluded_from_decision':True})
                    db.execute('UPDATE decisions SET members=? WHERE token=?',(json.dumps(previous),decision_token))
                    closed=[(t,c,json.dumps(previous) if t==decision_token else doc) for t,c,doc in closed]
                    decided.add(row['token'])
                    continue
                db.execute('INSERT INTO candidates VALUES (?,?,?,?,?) ON CONFLICT(token) DO UPDATE SET metrics=excluded.metrics',
                           (row['token'],row['speaker_id'],row['started'],row['created'],json.dumps(row['metrics'])))
            evidence=dict(db.execute('SELECT token,first_voice_ms FROM voice_evidence'))
            pending=db.execute('SELECT token,speaker,started,created,metrics FROM candidates ORDER BY started,token').fetchall()
            while pending:
                first=pending[0]
                if now-first[2]<WINDOW:break
                seen=set();group=[]
                for r in pending:
                    if 0<=r[2]-first[2]<=LATE_WINDOW and r[1] not in seen:
                        seen.add(r[1]);group.append(r)
                members=[{'token':r[0],'speaker_id':r[1],'audio_started_mono':r[2],**json.loads(r[4])} for r in group]
                for m in members:m['first_voice_ms']=evidence.get(m['token'],m.get('first_voice_ms'))
                ready=[m for m in members if m.get('ready') or score(m) is not None]
                ready_at=min(((m.get('eligible_mono') or m.get('ready_mono') or now) for m in ready),default=now)
                complete=len(ready)==len(members)
                timed_out=now-first[2]>=MAX_WAIT
                pending_voice=[(m,r[2]+m['first_voice_ms']/1000) for m,r in zip(members,group)
                               if score(m) is None and not m.get('ready') and m.get('first_voice_ms') is not None]
                sample_deadline=min(ready_at+.320,max((t+.220 for m,t in pending_voice),default=ready_at+GRACE))
                if not complete and not timed_out and (not ready or now<max(ready_at+GRACE,sample_deadline)):
                    # Do not let one pending cohort stall unrelated later conversations.
                    later=[r for r in pending if r[2]>first[2]+LATE_WINDOW]
                    if not later:break
                    pending=later
                    continue
                ranked,selection_basis=rank_candidates(members)
                # Do not freeze a mature sample against just one short block
                # from a slower decoder. Keep collecting concurrently, bounded
                # by the peer's first usable sample and the existing hard limit.
                partial=[m for m in members if score(m) is not None and 100<=m.get('voice_ms',0)<300
                         and not (m.get('observation_complete') or m.get('capture_finished'))]
                if ranked and ranked[0][1].get('voice_ms',0)>=300 and partial and not timed_out:
                    until=min(first[2]+MAX_WAIT,max((m.get('eligible_mono') or m.get('ready_mono') or
                        (m['audio_started_mono']+(m.get('first_voice_ms') or 0)/1000+.1))+SAMPLE_BALANCE_GRACE for m in partial))
                    if now<until:
                        later=[r for r in pending if r[2]>first[2]+LATE_WINDOW]
                        if not later:break
                        pending=later
                        continue
                if not ranked and not timed_out and not all(m.get('observation_complete') or m.get('capture_finished') for m in members):
                    later=[r for r in pending if r[2]>first[2]+LATE_WINDOW]
                    if not later:break
                    pending=later
                    continue
                winner=None;reason='no_usable_speech';margin=None
                if ranked and pending_voice:
                    reason='incomplete_comparison'
                elif ranked:
                    margin=round(ranked[0][0]-ranked[1][0],3) if len(ranked)>1 else None
                    if margin is not None and margin<3+5*(1-min(1,ranked[0][1].get('voice_ms',0)/200)):
                        reason='ambiguous'
                    else:
                        winner=ranked[0][1]['speaker_id'];reason='single' if len(members)==1 else 'speech_quality'
                refinement=db.execute('SELECT began,until FROM refinements WHERE token=?',(first[0],)).fetchone()
                if reason=='ambiguous' and selection_basis=='signal_quality' and stable_margin(ranked):
                    winner=ranked[0][1]['speaker_id'];reason='stable_speech_quality'
                if reason in ('ambiguous','incomplete_comparison') and not timed_out and not all(m.get('observation_complete') or m.get('capture_finished') for m in members):
                    if refinement is None:
                        refinement=(now,min(now+REFINE,first[2]+MAX_WAIT))
                        db.execute('INSERT INTO refinements VALUES (?,?,?,?)',(first[0],first[3],*refinement))
                    if now<refinement[1]:
                        later=[r for r in pending if r[2]>first[2]+LATE_WINDOW]
                        if not later:break
                        pending=later
                        continue
                # A registered peer without VAD evidence is not a measured loser.
                # Different firmware/FLAC buffering can publish its first speech
                # after another device already has a usable 100 ms sample.
                unconfirmed=[m for m in members if m.get('first_voice_ms') is None and not m.get('ready')
                    and not (m.get('observation_complete') or m.get('capture_finished'))]
                if ranked and unconfirmed and len(members)>1 and not timed_out:
                    measured_at=min(m.get('eligible_mono') or m.get('ready_mono') or
                        (m['audio_started_mono']+(m.get('first_voice_ms') or 0)/1000+.1) for _,m in ranked)
                    until=min(first[2]+MAX_WAIT,measured_at+UNCONFIRMED_PEER_GRACE)
                    if now<until:
                        db.execute('INSERT OR IGNORE INTO comparison_waits VALUES (?,?,?,?)',(first[0],first[3],now,until))
                        later=[r for r in pending if r[2]>first[2]+LATE_WINDOW]
                        if not later:break
                        pending=later
                        continue
                comparison=db.execute('SELECT began FROM comparison_waits WHERE token=?',(first[0],)).fetchone()
                # Once the bounded comparison ends, dispatch to exactly one
                # measured candidate even when its lead is inconclusive. A
                # null winner previously let every member run STT/AI/actions.
                low_confidence=reason in ('ambiguous','incomplete_comparison') and bool(ranked)
                if low_confidence:
                    winner=ranked[0][1]['speaker_id'];reason='best_available_speech'
                comparison_ms=round(max(0,(now-comparison[0])*1000),2) if comparison else 0
                refinement_ms=round(max(0,(now-refinement[0])*1000),2) if refinement else 0
                voice_starts=[r[2]+m['first_voice_ms']/1000 for r,m in zip(group,members) if m.get('first_voice_ms') is not None]
                after_voice=round(max(0,(now-min(voice_starts))*1000),2) if voice_starts else None
                for member in members:
                    member['decision_after_first_voice_ms']=after_voice
                    member['quality_score']=score(member)
                    member['low_confidence_selection']=low_confidence
                    member['selection_basis']=selection_basis
                    member['selection_score']=next((value for value,candidate in ranked if candidate['token']==member['token']),None)
                    member['corrected_level_db']=speech_level(member)
                    member['refinement_ms']=refinement_ms
                    member['sample_confidence']=round(min(1,member.get('voice_ms',0)/200),2)
                    member['score_margin_db']=margin
                    member['comparison_wait_ms']=comparison_ms
                db.execute('INSERT INTO decisions VALUES (?,?,?,?,?,?)',(first[0],first[3],json.dumps(members),winner,round((now-first[2])*1000,2),reason))
                selected={r[0] for r in group}
                db.executemany('DELETE FROM candidates WHERE token=?',[(token,) for token in selected])
                pending=[r for r in pending if r[0] not in selected]
            cutoff=time.time()-600
            db.execute('DELETE FROM decisions WHERE created<? OR token NOT IN (SELECT token FROM decisions ORDER BY created DESC LIMIT 100)',(cutoff,))
            db.execute('DELETE FROM candidates WHERE created<? OR token NOT IN (SELECT token FROM candidates ORDER BY created DESC LIMIT 800)',(cutoff,))
            db.execute('DELETE FROM voice_evidence WHERE created<? OR token NOT IN (SELECT token FROM voice_evidence ORDER BY created DESC LIMIT 800)',(cutoff,))
            db.execute('DELETE FROM capture_evidence WHERE created<? OR token NOT IN (SELECT token FROM capture_evidence ORDER BY created DESC LIMIT 800)',(cutoff,))
            db.execute('DELETE FROM playback_fingerprints WHERE until<? OR token NOT IN (SELECT token FROM playback_fingerprints ORDER BY created DESC LIMIT 50)',(time.time()-30,))
            db.execute('DELETE FROM refinements WHERE created<? OR token NOT IN (SELECT token FROM refinements ORDER BY created DESC LIMIT 100)',(cutoff,))
            db.execute('DELETE FROM acoustic_signatures WHERE created<? OR token NOT IN (SELECT token FROM acoustic_signatures ORDER BY created DESC LIMIT 100)',(time.time()-30,))
            db.execute('DELETE FROM comparison_waits WHERE created<? OR token NOT IN (SELECT token FROM comparison_waits ORDER BY created DESC LIMIT 100)',(cutoff,))

class Reporter:
    def __init__(self,path):
        self.store=Store(path);self.queue=queue.Queue(maxsize=64)
        threading.Thread(target=self.run,name='speaker-shadow',daemon=True).start()
    def submit(self,row):
        try:self.queue.put_nowait(row)
        except queue.Full:pass
    def run(self):
        pending={};active_until=0
        while True:
            try:
                row=self.queue.get(timeout=.025 if time.monotonic()<active_until else None)
                pending[(row['token'],row.get('kind','candidate'))]=row;active_until=time.monotonic()+MAX_WAIT+.1
                for _ in range(63):
                    try:row=self.queue.get_nowait();pending[(row['token'],row.get('kind','candidate'))]=row
                    except queue.Empty:break
            except queue.Empty:pass
            if not pending and time.monotonic()>active_until:continue
            try:self.store.update(list(pending.values()))
            except Exception:logging.debug('[speaker-shadow] diagnostic write skipped',exc_info=True)
            finally:pending.clear()

class Probe:
    def __init__(self,reporter,speaker,clock=time.monotonic,app=None,microphone_gain_db=0):
        from collections import deque
        self.reporter=reporter;self.speaker=speaker;self.clock=clock;self.app=app;self.signature_samples=0;self.audio_signature=None
        self.started=clock();self.created=time.time();self.token=uuid.uuid4().hex
        self.microphone_gain_db=microphone_gain_db
        self.noise_history=deque(maxlen=128);self.total_samples=0
        self.samples=0;self.power=0.;self.clipped=0;self.observed_samples=0
        self.noise_power=None;self.first_voice_ms=None;self.ready=False;self.ready_mono=None
        self.last_sent=-1;self.published=False;self.eligible_mono=None;self.capture_reported=False
        self.observation_complete=False;self.capture_finished=False;self.block_snrs=[];self.block_samples=0;self.block_power=0.
        self._publish(force=True)
    def _publish(self,force=False):
        now=self.clock()
        if not force and self.last_sent>=0 and now-self.last_sent<.04:return
        self.last_sent=now;self.published=True
        self.reporter.submit({'token':self.token,'speaker_id':self.speaker,'started':self.started,'created':self.created,'metrics':self._metrics()})
    def _metrics(self):
        level=10*math.log10(max(self.power/max(1,self.samples),1e-12)) if self.samples else None
        noise=10*math.log10(max(self.noise_power,1e-12)) if self.noise_power is not None else None
        metrics={'observer_version':12,'microphone_gain_db':self.microphone_gain_db,'voiced':self.first_voice_ms is not None,'ready':self.ready,
                 'observation_complete':self.observation_complete,'capture_finished':self.capture_finished,'block_snrs':list(self.block_snrs),'ready_mono':self.ready_mono,'eligible_mono':self.eligible_mono,'first_voice_ms':self.first_voice_ms,
                 'voice_ms':round(self.samples/16,1),'audio_ms':round(self.observed_samples/16,1),
                 'level_db':round(level,2) if level is not None else None,
                 'noise_db':round(noise,2) if noise is not None else None,
                 'snr_db':round(max(-20,min(40,level-noise)),2) if level is not None and noise is not None else None,
                 'clipping':round(self.clipped/max(1,self.samples),4),
                 'continuity':round(self.samples/max(1,self.observed_samples),3)}
        return metrics
    def feed(self,pcm,voiced):
        if self.observation_complete:return
        if self.clock()-self.started>MAX_WAIT:
            self.finish();return
        import numpy as np
        pcm=np.asarray(pcm,dtype='float32').reshape(-1)[:6400]
        if not len(pcm):return
        self.total_samples+=len(pcm)
        first_voice=voiced and self.first_voice_ms is None
        if first_voice:
            self.first_voice_ms=round((self.clock()-self.started)*1000,2)
            # Exclude the last 200 ms: VAD confirmation trails the actual onset.
            background=[(power,n) for end,power,n in self.noise_history if end<=self.total_samples-3200]
            if len(background)>=3 and sum(n for power,n in background)>=960:
                self.noise_power=max(float(np.percentile([power for power,n in background],20)),1e-10)
            self.reporter.submit({'kind':'voice','token':self.token,'created':self.created,'first_voice_ms':self.first_voice_ms})
        if self.first_voice_ms is None:
            self.noise_history.append((self.total_samples,float(np.dot(pcm,pcm))/len(pcm),len(pcm)))
        else:
            remaining=max(0,12800-self.observed_samples);pcm=pcm[:remaining]
            if voiced:pcm=pcm[:max(0,9600-self.samples)]
            self.observed_samples+=len(pcm)
            if voiced and len(pcm):
                self.samples+=len(pcm);self.power+=float(np.dot(pcm,pcm))
                self.clipped+=int(np.count_nonzero(np.abs(pcm)>=.98))
                offset=0
                while offset<len(pcm) and len(self.block_snrs)<6:
                    part=pcm[offset:offset+1600-self.block_samples]
                    self.block_samples+=len(part);self.block_power+=float(np.dot(part,part));offset+=len(part)
                    if self.block_samples==1600:
                        if self.noise_power is not None:
                            self.block_snrs.append(round(10*math.log10(max(self.block_power/1600,1e-12)/self.noise_power),2))
                        self.block_samples=0;self.block_power=0.

            if self.samples>=1600 and self.eligible_mono is None:self.eligible_mono=self.clock()
            if not self.ready and (self.samples>=3200 or self.observed_samples>=6400):
                self.ready=True;self.ready_mono=self.clock()
            if self.samples>=9600 or self.observed_samples>=12800:self.observation_complete=True
        self._publish(force=first_voice or self.observation_complete or not self.published)
    def finish(self,diagnostics=None):
        if not self.capture_finished:
            self.capture_finished=True;self.observation_complete=True
            if not self.ready:self.ready=True;self.ready_mono=self.clock()
            self._publish(force=True)
        if diagnostics is not None and not self.capture_reported:
            self.capture_reported=True
            self.reporter.submit({'kind':'capture','token':self.token,'created':self.created,'metadata':{**diagnostics,'final_observation':self._metrics()}})

    def observe_audio(self,activity):
        if self.app is None or activity.samples-self.signature_samples<3200:return
        self.signature_samples=activity.samples
        from arbitration_gate import signature
        value=signature(activity,self.clock())
        if value:
            self.audio_signature=value
            self.reporter.submit({'kind':'signature','token':self.token,'created':self.created,'signature':value})
    def context(self):
        return {'token':self.token,'speaker':self.speaker,'started':self.started,'signature':self.audio_signature}
    def permit(self):
        from arbitration_gate import decide
        return decide(self.app,self.token,self.speaker,self.started,self.audio_signature)
    def record_suppression(self,verdict,stream,capture_seconds):
        from arbitration_gate import report_suppression
        if self.app is not None:report_suppression(self.app,self.speaker,verdict,stream,capture_seconds)

_REPORTERS={};_LOCK=threading.Lock()
def factory(app,speaker_id=None):
    app=Path(app);shared=shared_app(app)
    if read_json(shared/'speaker_arbitration.json',{}).get('mode') not in ('shadow','active'):return None
    path=db_path(app)
    with _LOCK:
        if path not in _REPORTERS:_REPORTERS[path]=Reporter(path)
        reporter=_REPORTERS[path]
    # A worker's directory is its stable speaker key; the compatibility process is primary.
    speaker=speaker_id or (app.parent.name if app.parent.parent.name in ('device_agents','device_checks') else 'primary')
    if speaker!='primary' and not re.fullmatch('[a-f0-9]{16}',speaker):raise ValueError('Invalid arbitration speaker identity')
    calibration=read_json(shared/'speaker_arbitration.json',{}).get('microphone_gain_db',{})
    gain=calibration.get(speaker,0) if isinstance(calibration,dict) else 0
    if isinstance(gain,bool) or not isinstance(gain,(int,float)) or not math.isfinite(gain) or abs(gain)>20:gain=0
    return lambda:Probe(reporter,speaker,app=shared,microphone_gain_db=gain)

def snapshot(app,allowed=None):
    config=read_json(shared_app(app)/'speaker_arbitration.json',{})
    result={'mode':config.get('mode','off'),'echo_guard_enabled':config.get('echo_guard') is True,'algorithm_version':12,'sample_balance_grace_ms':300,'unconfirmed_peer_grace_ms':550,'refinement_budget_ms':250,'window_ms':250,'late_window_ms':650,'minimum_voice_ms':100,'speech_sample_ms':200,'candidate_grace_ms':120,'max_observation_ms':3000,'added_wait_ms':0,'decisions':[]}
    path=db_path(app)
    if not path.exists():return result
    try:
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.01) as db:
            rows=db.execute('SELECT created,members,winner,elapsed,reason FROM decisions WHERE created>? ORDER BY created DESC LIMIT 100',(time.time()-600,)).fetchall()
            try:evidence=dict(db.execute('SELECT token,first_voice_ms FROM voice_evidence'))
            except sqlite3.OperationalError:evidence={}
            try:captures={token:json.loads(document) for token,document in db.execute('SELECT token,metadata FROM capture_evidence')}
            except sqlite3.OperationalError:captures={}
        for created,members,winner,elapsed,reason in rows:
            members=json.loads(members)
            for member in members:
                member['first_voice_ms']=evidence.get(member['token'],member.get('first_voice_ms'))
                member['capture']=captures.get(member['token'])
            if allowed is not None and not any(m['speaker_id'] in allowed for m in members):continue
            result['decisions'].append({'created':created,'candidates':members,'winner':winner,'decision_ms':elapsed,'reason':reason,'identity_verified':all(m.get('observer_version',0)>=2 for m in members),'algorithm_version':min((m.get('observer_version',0) for m in members),default=0),'refinement_ms':members[0].get('refinement_ms',0) if members else 0,'comparison_wait_ms':members[0].get('comparison_wait_ms',0) if members else 0,'after_voice_ms':members[0].get('decision_after_first_voice_ms') if members else None})
            if len(result['decisions'])>=30:break
    except (sqlite3.Error,ValueError,OSError):result['error']='Pomiar chwilowo niedostępny; obsługa głosu działa niezależnie.'
    # Post-capture timing correlation is diagnostic only: never rewrites an election.
    decisions=result['decisions']
    def interval(member):
        capture=member.get('capture') or {}
        if capture.get('decoded_ms',0)<800 or 'audio_started_mono' not in member or any(k not in capture for k in ('capture_ms','transport_gap_ms')):return None
        end=member['audio_started_mono']+(capture['capture_ms']-capture['transport_gap_ms'])/1000
        return end-capture['decoded_ms']/1000,capture['decoded_ms']/1000
    for current in decisions:
        for previous in decisions:
            if not 0<current['created']-previous['created']<=2:continue
            if {m['speaker_id'] for m in current['candidates']} & {m['speaker_id'] for m in previous['candidates']}:continue
            pairs=[(interval(a),interval(b)) for a in current['candidates'] for b in previous['candidates']]
            if any(a and b and abs(a[0]-b[0])<=.250 and abs(a[1]-b[1])<=.250 for a,b in pairs):
                current['possible_buffered_match']={'created':previous['created'],'evidence':'audio_timing_only'}
                break
    return result
