"""Local Cast ringtone, served only to the configured speaker. No Google upstream."""
import io,math,struct,threading,time,uuid,wave,re,logging
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

def ringtone(seconds=30):
 rate=16000;pcm=bytearray()
 for n in range(rate*seconds):
  t=n/rate;phase=t%2
  beat=phase%0.4
  active=phase<1.2 and beat<.24
  edge=min(1,beat/.015,max(0,(.24-beat)/.02)) if active else 0
  frequency=520 if int(phase/.4)%2==0 else 650
  value=int(32767*.24*edge*(math.sin(2*math.pi*frequency*t)+.15*math.sin(4*math.pi*frequency*t))/1.15)
  pcm.extend(struct.pack('<h',value))
 out=io.BytesIO()
 with wave.open(out,'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(rate);f.writeframes(pcm)
 return out.getvalue()

class TimerPlayer:
 def __init__(self,mini,host,port=8136):
  self.mini=mini;self.host=host;self.port=port;self.target=None;self.browser=None
  self.connect_lock=threading.Lock();self.closed=False
  self.route='';self.audio=b'';self.fetched=threading.Event();self.playing=threading.Event();self.url=None
  owner=self
  class Handler(BaseHTTPRequestHandler):
   def do_GET(self):
    if self.client_address[0]!=owner.mini or self.path!=owner.route or not owner.audio:self.send_error(404);return
    data=owner.audio;start=0;end=len(data)-1;code=200
    value=self.headers.get('Range')
    if value:
     m=re.fullmatch(r'bytes=(\d+)-(\d*)',value)
     if not m:self.send_error(416);return
     start=int(m[1]);end=min(end,int(m[2]) if m[2] else end);code=206
    if start>end:self.send_error(416);return
    self.send_response(code);self.send_header('Content-Type','audio/wav');self.send_header('Accept-Ranges','bytes')
    self.send_header('Content-Length',str(end-start+1))
    if code==206:self.send_header('Content-Range',f'bytes {start}-{end}/{len(data)}')
    self.end_headers()
    try:self.wfile.write(data[start:end+1]);owner.fetched.set()
    except (BrokenPipeError,ConnectionResetError):pass
   def log_message(self,*a):pass
  self.server=ThreadingHTTPServer((host,port),Handler);self.server.daemon_threads=True
  self.thread=threading.Thread(target=self.server.serve_forever,name='timer-audio',daemon=True);self.thread.start()
 def new_media_status(self,status):
  if self.url and status.content_id==self.url and status.player_state=='PLAYING':self.playing.set()
 def warm(self):
  def run():
   try:self.connect();logging.info('[timer] Cast connection prepared; receiver not launched')
   except Exception as error:logging.info('[timer] Cast prewarm unavailable error_type=%s',type(error).__name__)
  threading.Thread(target=run,name='timer-cast-prewarm',daemon=True).start()
 def connect(self):
  with self.connect_lock:
   if self.closed:raise RuntimeError('Timer player closed')
   try:self._connect()
   except Exception:
    if self.target:
     try:self.target.disconnect(timeout=2)
     except Exception:pass
    if self.browser:self.browser.stop_discovery()
    self.target=None;self.browser=None
    raise
 def _connect(self):
  if self.target is not None:return
  import pychromecast
  casts,self.browser=pychromecast.get_chromecasts(known_hosts=[self.mini],timeout=4,tries=1,retry_wait=1)
  self.target=next((c for c in casts if c.cast_info.host==self.mini),None)
  if self.target is None:raise RuntimeError('Timer speaker unavailable')
  self.target.wait(timeout=8);self.target.media_controller.register_status_listener(self)
 def ensure_receiver(self):
  # Reuse the existing receiver instead of requesting a fresh launch.
  if getattr(self.target.status,'app_id',None)!='CC1AD845':
   self.target.start_app('CC1AD845',timeout=12)
 def ring(self,cancel,seconds=30):
  self.connect()
  if cancel.is_set():return {'cancelled':True}
  self.audio=ringtone(seconds);self.route='/timer-'+uuid.uuid4().hex+'.wav';self.url=f'http://{self.host}:{self.port}{self.route}'
  self.fetched.clear();self.playing.clear()
  try:
   self.ensure_receiver()
   if cancel.is_set():return {'cancelled':True}
   self.target.media_controller.play_media(self.url,'audio/wav',title='Timer Mini')
   deadline=time.monotonic()+12
   while not self.playing.wait(.1):
    if cancel.is_set():return {'cancelled':True}
    if time.monotonic()>deadline:raise TimeoutError('Timer playback not confirmed')
   cancel.wait(seconds)
   return {'fetched':self.fetched.is_set(),'playing_confirmed':True,'cancelled':cancel.is_set()}
  finally:
   # Never stop a different media item that the user started meanwhile.
   if self.target and self.target.media_controller.status.content_id==self.url:
    self.target.media_controller.stop()
   self.audio=b'';self.route=''
 def close(self):
  self.closed=True
  self.server.shutdown();self.server.server_close()
  with self.connect_lock:
   if self.target:self.target.disconnect(timeout=3)
   if self.browser:self.browser.stop_discovery()
