"""Synthetic local speech test; no speaker playback or device/network changes."""
import json,tempfile,time,wave
from pathlib import Path
from piper_worker import PiperSpeechWorker
from privacy import temp_root
root=Path(__file__).resolve().parents[1]
started=time.monotonic()
worker=PiperSpeechWorker()
loaded=time.monotonic()-started
try:
    with tempfile.TemporaryDirectory(prefix='gosia-check-',dir=temp_root(root/'app')) as d:
        p=Path(d); text=p/'text.txt'; output=p/'speech.wav'
        text.write_text('Dzień dobry. Jestem Gosia. Asystent jest gotowy.',encoding='utf-8')
        started=time.monotonic(); worker.speak(text,output); elapsed=time.monotonic()-started
        with wave.open(str(output),'rb') as wav:
            assert wav.getnframes()>0 and wav.getnchannels()==1
            print(json.dumps({'voice':'pl_PL-gosia-medium','load_seconds':round(loaded,3),
                'synthesis_seconds':round(elapsed,3),'audio_seconds':round(wav.getnframes()/wav.getframerate(),3),
                'sample_rate':wav.getframerate(),'playback':False}))
finally: worker.close()
