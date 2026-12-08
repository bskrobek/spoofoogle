"""Bounded repetition diagnostics. No persisted audio, fingerprints or tokens."""
from collections import Counter
import hashlib,threading,time
import numpy as np
from privacy import settings,metric,transcript_diagnostic

def active(root):
 p=settings(root)
 return p['save_transcripts'] and (p['transcript_until']==0 or time.time()<p['transcript_until'])

def packet_counts(chunks):
 hashes=[hashlib.blake2s(c,digest_size=12).digest() for c in chunks if len(c)>=64]
 counts=Counter(hashes)
 return {'packet_count':len(chunks),'compared_packet_count':len(hashes),
  'identical_packet_extras':sum(n-1 for n in counts.values()),
  'adjacent_identical_packets':sum(a==b for a,b in zip(hashes,hashes[1:]))}

def segment_summary(segments):
 return [{k:round(float(getattr(s,k)),3) for k in ('start','end','avg_logprob','no_speech_prob','compression_ratio')
  if isinstance(getattr(s,k,None),(int,float))} for s in segments[:12]]

def pcm_counts(pcm):
 blocks=[pcm[i:i+3200] for i in range(0,len(pcm)-3199,3200)]
 voiced=[b for b in blocks if float(np.sqrt(np.mean(b*b)))>0.003]
 counts=Counter(hashlib.blake2s(b.tobytes(),digest_size=12).digest() for b in voiced)
 return {'nonquiet_pcm_blocks':len(voiced),'identical_nonquiet_pcm_extras':sum(n-1 for n in counts.values())}

def schedule_stop_comparison(engine,root,pcm,speech,text,segments,stream,sequence):
 if not active(root) or getattr(engine,'_diagnostic_pending',False):return
 if not speech or len(pcm)>16000*10:return
 start=max(0,speech[0]['start']-3200);end=min(len(pcm),speech[-1]['end']+3200)
 sample=pcm[start:end].copy();summary=segment_summary(segments)
 engine._diagnostic_pending=True
 def run():
  locked=False
  try:
   locked=engine.lock.acquire(blocking=False)
   if not locked or engine._closed or not active(root):return
   t=time.monotonic()
   from speech_preferences import load
   from speech_languages import transcription_language
   result,_=engine.model.transcribe(sample,language=transcription_language(load(root)),beam_size=1,temperature=0,
    max_new_tokens=128,condition_on_previous_text=False,initial_prompt=load(root)['whisper_prompt'],vad_filter=False)
   result=list(result);candidate=' '.join(s.text for s in result).strip()
   metric(root,'stt_diagnostic',{'stream':stream,'sequence':sequence,'comparison':'stop_vad_margin_same_prompt',
    'seconds':round(time.monotonic()-t,3),'full_audio_seconds':round(len(pcm)/16000,3),
    'cropped_audio_seconds':round(len(sample)/16000,3),'full_segments':summary,'comparison_segments':segment_summary(result),
    **pcm_counts(sample)})
   transcript_diagnostic(root,text,{'route':'stop_full'})
   transcript_diagnostic(root,candidate,{'route':'stop_comparison'})
  except Exception as error:
   import logging
   logging.warning('[stt-diagnostic] comparison failed type=%s',type(error).__name__)
  finally:
   if locked:engine.lock.release()
   engine._diagnostic_pending=False
 # Terminal frames are queued before scheduling. Never wait for the model here.
 timer=threading.Timer(.1,run);timer.daemon=True;timer.start()
