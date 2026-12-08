"""Persistent Cast connection and local WAV endpoint, reused between questions."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import logging
import re
import subprocess
import tempfile
import threading
import time
import uuid
import pychromecast


class CastSpeaker:
    def __init__(self, host, mini, port=8135):
        self.host, self.mini, self.port = host, mini, port
        self.audio, self.route = b'', ''
        self.played = threading.Event()
        self.finished = threading.Event()
        self.failed = threading.Event()
        self.error = None
        self.on_playing = None
        self.media_url = None
        self.target, self.browser, self.server = None, None, None
        casts, self.browser = pychromecast.get_chromecasts(known_hosts=[mini], timeout=5, tries=None, retry_wait=1)
        self.target = next((c for c in casts if c.cast_info.host == mini), None)
        if self.target is None:
            self.close()
            raise RuntimeError('Mini not discovered')
        self.target.wait(timeout=10)
        self.target.media_controller.register_status_listener(self)
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.client_address[0] != mini or self.path != owner.route:
                    self.send_error(404)
                    return
                data = owner.audio
                start, end, code = 0, len(data)-1, 200
                requested = self.headers.get('Range')
                if requested:
                    match = re.fullmatch(r'bytes=(\d+)-(\d*)', requested)
                    if not match:
                        self.send_error(416)
                        return
                    start = int(match[1])
                    end = min(int(match[2]) if match[2] else end, end)
                    code = 206
                if start > end:
                    self.send_error(416)
                    return
                self.send_response(code)
                self.send_header('Content-Type', 'audio/wav')
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Content-Length', str(end-start+1))
                if code == 206:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{len(data)}')
                self.end_headers()
                self.wfile.write(data[start:end+1])
                logging.info('[cast] fetched %s WAV bytes', end-start+1)
            def log_message(self, *args):
                pass
        try:
            self.server = ThreadingHTTPServer((host, port), Handler)
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            self.target.start_app('CC1AD845', timeout=15)
        except Exception:
            self.close()
            raise
        logging.info('[cast] warm connection ready: %s', self.target.cast_info.friendly_name)

    def new_media_status(self, status):
        logging.info('[cast] status=%s reason=%s time=%s', status.player_state, status.idle_reason, status.current_time)
        if not self.media_url or status.content_id != self.media_url:
            return
        if status.player_state == 'PLAYING' and not self.played.is_set():
            self.played.set()
            callback, self.on_playing = self.on_playing, None
            if callback:
                callback()
        if status.idle_reason == 'FINISHED' and self.played.is_set():
            self.finished.set()

    def load_media_failed(self, queue_item_id, error_code):
        self.error = error_code
        self.failed.set()

    def begin_turn(self):
        if self.target.status.app_id != 'CC1AD845':
            self.target.start_app('CC1AD845', timeout=10)
        logging.info('[cast] media receiver ready for local response')

    def speak(self, text, on_playing=None):
        with tempfile.TemporaryDirectory(prefix='mini-answer-') as folder:
            folder = Path(folder)
            text_path, wav_path = folder / 'text.txt', folder / 'speech.wav'
            text_path.write_text(text, encoding='utf-8')
            result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-File',
                                     str(Path(__file__).with_name('speak.ps1')), '-TextFile', str(text_path),
                                     '-OutputPath', str(wav_path)], capture_output=True, timeout=20)
            if result.returncode:
                raise RuntimeError('SAPI failed: ' + result.stderr.decode(errors='replace')[-1000:])
            self.audio = wav_path.read_bytes()
        self.route = '/' + uuid.uuid4().hex + '.wav'
        self.played.clear()
        self.finished.clear()
        self.failed.clear()
        self.on_playing = on_playing
        self.media_url = f'http://{self.host}:{self.port}{self.route}'
        self.target.media_controller.play_media(self.media_url, 'audio/wav', title='Asystent')
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if self.failed.is_set():
                raise RuntimeError(f'Cast load error: {self.error}')
            if self.finished.wait(timeout=0.1):
                logging.info('[cast] local speech finished')
                self.audio = b''
                return
        raise TimeoutError('Mini did not report completed playback')

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if self.target:
            try:
                if self.target.status and self.target.status.app_id == 'CC1AD845':
                    self.target.quit_app(timeout=5)
            except Exception:
                logging.exception('[cast] receiver cleanup failed')
            self.target.disconnect(timeout=5)
        if self.browser:
            self.browser.stop_discovery()
