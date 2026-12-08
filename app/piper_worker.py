"""Persistent local Piper voice with live model/speed selection; no playback."""
import os
from pathlib import Path
import tempfile
import threading
import wave
from privacy import temp_root
from speech_preferences import load as load_speech_preferences
ROOT=Path(__file__).resolve().parent
class PiperSpeechWorker:
    def __init__(self):
        self.lock=threading.Lock();self.voice=None;self.closed=False;self.model_path=None
        self._ensure_voice(load_speech_preferences(ROOT))
    def _ensure_voice(self,settings):
        # Explicit validated profile settings take precedence over a legacy environment override.
        import json
        config=ROOT/'speech_preferences.json'
        configured=config.exists() and 'piper_voice' in json.loads(config.read_text(encoding='utf-8-sig'))
        selected=ROOT.parent/'models/piper'/(settings['piper_voice']+'.onnx')
        model=selected if configured else Path(os.environ.get('MINI_PIPER_MODEL',str(selected)))
        if model==self.model_path:return
        if not model.is_file() or not Path(str(model)+'.json').is_file():raise RuntimeError('Local Piper model and config required')
        from piper import PiperVoice
        voice=PiperVoice.load(str(model))
        if os.environ.get('MINI_PIPER_NO_SPIN')=='1':
            import onnxruntime as ort
            options=ort.SessionOptions();options.intra_op_num_threads=max(1,min(2,os.cpu_count() or 1));options.inter_op_num_threads=1
            options.add_session_config_entry('session.intra_op.allow_spinning','0')
            options.add_session_config_entry('session.inter_op.allow_spinning','0')
            voice.session=ort.InferenceSession(str(model),sess_options=options,providers=['CPUExecutionProvider'])
        self.voice=voice;self.model_path=model;self.voice_id=model.stem
    def speak(self,text_file,output_path):
        with self.lock:
            if self.closed:raise RuntimeError('Piper worker closed')
            settings=load_speech_preferences(ROOT);self._ensure_voice(settings)
            text=Path(text_file).read_text(encoding='utf-8-sig')
            if not text.strip() or len(text)>12000:raise ValueError('Invalid synthesis text')
            kwargs={}
            if settings['piper_speed']!=1.0:
                from piper import SynthesisConfig
                kwargs['syn_config']=SynthesisConfig(length_scale=1.0/settings['piper_speed'])
            with wave.open(str(output_path),'wb') as output:self.voice.synthesize_wav(text,output,**kwargs)
    def warm(self):
        def prime():
            try:
                with tempfile.TemporaryDirectory(prefix='mini-piper-warm-',dir=temp_root(ROOT)) as d:
                    p=Path(d);(p/'text.txt').write_text('Gotowe.',encoding='utf-8');self.speak(p/'text.txt',p/'warm.wav')
            except Exception:pass
        threading.Thread(target=prime,name='piper-prewarm',daemon=True).start()
    def chunks(self,text):
        """Yield one sentence at a time; the consumer owns playback and backpressure."""
        from voice_agent_budget import check_cancelled
        if not isinstance(text,str) or not text.strip() or len(text)>12000:raise ValueError('Invalid synthesis text')
        with self.lock:
            if self.closed:raise RuntimeError('Piper worker closed')
            settings=load_speech_preferences(ROOT);self._ensure_voice(settings)
            from piper import SynthesisConfig
            iterator=iter(self.voice.synthesize(text,syn_config=SynthesisConfig(length_scale=1.0/settings['piper_speed'])))
            while True:
                check_cancelled()
                try:chunk=next(iterator)
                except StopIteration:return
                check_cancelled()
                yield chunk.audio_float_array,chunk.sample_rate
    def close(self):
        with self.lock:self.closed=True;self.voice=None
