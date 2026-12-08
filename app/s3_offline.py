"""Experimental server-only S3 transport; no outbound connections.

run_offline_s3 accepts an already established TLS socket. The caller owns TLS,
SNI routing, deadlines and the Whisper/DeepSeek/SAPI/Cast callback. HEADERS-only
startup is a hypothesis awaiting device validation, not a complete S3 emulator.
"""
from collections import defaultdict, deque
from dataclasses import dataclass, field
import logging
import json
from pathlib import Path
import queue
import re
import select
import threading
import time

from speech_preferences import load as load_speech_preferences
from voice_agent_budget import VoiceTurnCancelled
from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import (RequestReceived, DataReceived, StreamEnded, StreamReset,
                       ConnectionTerminated)
from h2.exceptions import StreamClosedError
from s3_bootstrap_control import make_ack as make_bootstrap_ack


def fields(data):
    def varint(offset):
        value = 0
        for shift in range(0, 70, 7):
            if offset >= len(data):
                raise ValueError('truncated protobuf varint')
            byte = data[offset]
            offset += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value, offset
        raise ValueError('oversized protobuf varint')
    offset, result = 0, []
    while offset < len(data):
        tag, offset = varint(offset)
        number, wire = tag >> 3, tag & 7
        if not number:
            raise ValueError('protobuf field zero')
        if wire == 0:
            value, offset = varint(offset)
        elif wire in (1, 2, 5):
            if wire == 2:
                length, offset = varint(offset)
            else:
                length = 8 if wire == 1 else 4
            if offset + length > len(data):
                raise ValueError('truncated protobuf bytes')
            value = data[offset:offset + length]
            offset += length
        else:
            raise ValueError('unsupported protobuf wire type')
        result.append((number, wire, value))
        if len(result) > 1000:
            raise ValueError('too many protobuf fields')
    return result


class GrpcReader:
    def __init__(self):
        self.pending = bytearray()

    def feed(self, data):
        self.pending.extend(data)
        messages = []
        while len(self.pending) >= 5:
            length = int.from_bytes(self.pending[1:5], 'big')
            if length > 4_000_000 or self.pending[0] != 0:
                raise ValueError('unsupported compressed or oversized gRPC message')
            if len(self.pending) < length + 5:
                break
            raw = bytes(self.pending[:length + 5])
            del self.pending[:length + 5]
            messages.append((raw, fields(raw[5:])))
        return messages


def _vi(value):
    out = bytearray()
    while value >= 128:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)


def _grpc(body):
    return b'\x00' + len(body).to_bytes(4, 'big') + body


def load_control_config(source=None):
    """Read only stream3's first config250816231; no operations/audio replay.

    This historical opaque config is experimental, not a current-session config.
    The caller explicitly opts into its use. Pings are freshly generated later.
    """
    if source is None:
        data=(Path(__file__).parent/'assets'/'control_config.grpc').read_bytes()
        parsed=GrpcReader().feed(data)
        if len(parsed)!=1 or parsed[0][0]!=data or not any(n==250816231 for n,w,v in parsed[0][1]) or any(n not in (5,250816231) for n,w,v in parsed[0][1]):
            raise ValueError('Invalid standalone control config')
        return data
    data = Path(source).read_bytes()
    offset, collected = 0, bytearray()
    while offset + 9 <= len(data):
        length = int.from_bytes(data[offset:offset + 3], 'big')
        kind, flags = data[offset + 3:offset + 5]
        stream = int.from_bytes(data[offset + 5:offset + 9], 'big') & 0x7fffffff
        payload = data[offset + 9:offset + 9 + length]
        if len(payload) != length:
            raise ValueError('Truncated recorded HTTP/2 frame')
        if kind == 0 and stream == 3:
            if flags & 8:
                pad = payload[0]
                payload = payload[1:len(payload) - pad]
            collected.extend(payload)
        offset += 9 + length
    for raw, parsed in GrpcReader().feed(collected):
        if any(n == 250816231 and w == 2 for n, w, v in parsed):
            if any(n not in (5, 250816231) for n, w, v in parsed):
                raise ValueError('Unexpected fields in recorded config')
            return raw
    raise ValueError('No control config in recorded stream3')


@dataclass
class Turn:
    reader: GrpcReader = field(default_factory=GrpcReader)
    saw_wake: bool = False
    captured: bytearray = field(default_factory=bytearray)
    started: float = 0
    last_audio: float = 0
    processing: bool = False
    reset: bool = False
    closing: bool = False
    input_ended: bool = False
    output_ended: bool = False
    sequence: int = 0
    decoder: object = None
    voiced: bool = False
    last_voice: float = 0
    followup: bool = False
    saw_init: bool = False
    control_started: float = 0
    last_incoming: float = 0
    continuation_audio: bool = False
    end_conversation: bool = False
    activity: object = None
    resampler: object = None
    source_channels: int = 0
    source_sample_rate: int = 0
    arbitration_probe: object = None
    arbitration_attempted: bool = False
    acoustic_observer: object = None


class OfflineS3:
    def __init__(self, flac_header, on_question, speech_stop=False,
                 capture_limit=5, clock=time.monotonic, start_worker=None,
                 max_capture_bytes=8_000_000, control_config=None,
                 control_idle_timeout=3, debug_dir=None, control_max_duration=5,
                 on_continuation=None, bootstrap_control_ack=False, arbitration_factory=None,endpoint_root=None,acoustic_factory=None):
        self.local = H2Connection(config=H2Configuration(client_side=False,
                                                       header_encoding='utf-8'))
        self.local.initiate_connection()
        self.turns, self.pending = {}, defaultdict(deque)
        self.output = queue.Queue()
        self.dead = False
        self.flac_header, self.on_question = flac_header, on_question
        self.on_continuation = on_continuation
        self.arbitration_factory = arbitration_factory
        self.acoustic_factory = acoustic_factory
        self.bootstrap_control_ack = bootstrap_control_ack
        self.speech_stop, self.capture_limit = speech_stop, capture_limit
        self.clock, self.max_capture_bytes = clock, max_capture_bytes
        self.start_worker = start_worker or self._thread
        self.voice_completed = False
        self.conversation_ended = False
        self.endpoint_settings={'speech_end_silence':.5,'speech_endpoint_mode':'observe','followup_idle_seconds':4.0}
        self.endpoint_checked_at=None
        self.endpoint_root=Path(endpoint_root) if endpoint_root is not None else Path(__file__).resolve().parent
        self.control_config = control_config
        self.control_idle_timeout = min(5, max(0.1, control_idle_timeout))
        self.control_max_duration = min(5, max(0.1, control_max_duration))
        self.debug_dir = Path(debug_dir) if debug_dir is not None else None
        self.debug_connection = time.time_ns()
        self.debug_serial = 0
        if control_config is not None:
            parsed = GrpcReader().feed(control_config)
            if len(parsed) != 1 or parsed[0][0] != control_config or not any(
                    n == 250816231 and w == 2 for n, w, v in parsed[0][1]) or any(
                    n not in (5, 250816231) for n, w, v in parsed[0][1]):
                raise ValueError('Expected one config-only gRPC message')
        if speech_stop:
            import av
            self.av = av

    @staticmethod
    def _thread(fn):
        threading.Thread(target=fn, name='s3-offline-question', daemon=True).start()

    def _close(self, stream, status='0', message=None):
        turn = self.turns.get(stream)
        if turn is None or turn.closing or turn.reset:
            return
        turn.closing = True
        trailers = [('grpc-status', status)]
        if message:
            trailers.append(('grpc-message', message))
        self.pending[stream].append(('trailers', trailers))

    def _control_end(self, stream, reason):
        turn = self.turns[stream]
        if turn.closing or turn.reset or turn.processing:
            return
        self.pending[stream].append(('data', _grpc(b'\x08\x01')))
        self._close(stream)
        logging.info('[s3-offline] control end stream=%s reason=%s', stream, reason)

    def _debug(self, stream, parsed):
        if self.debug_dir is None:
            return
        # Never persist raw init/context/auth values or HTTP request headers.
        def describe(items, depth=0):
            rows = []
            for number, wire, value in items:
                row = {'number': number, 'wire': wire}
                if isinstance(value, bytes):
                    row['length'] = len(value)
                    row['type_labels'] = [v.decode('ascii') for v in re.findall(
                        rb'assistant\.api\.[A-Za-z_.]+', value)[:30]]
                    if depth < 6:
                        try:
                            nested = fields(value)
                        except ValueError:
                            nested = []
                        if nested:
                            row['fields'] = describe(nested, depth + 1)
                else:
                    row['integer'] = value
                rows.append(row)
            return rows
        self.debug_serial += 1
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        document = {'connection_id': self.debug_connection, 'stream': stream,
                    'received_unix_ns': time.time_ns(), 'fields': describe(parsed)}
        path = self.debug_dir / f's3_control_{self.debug_connection}_{stream}_{self.debug_serial}.json'
        path.write_text(json.dumps(document, indent=2), encoding='utf-8')

    def _audio(self, turn, payload):
        now = self.clock()
        if not turn.last_audio:
            turn.started = now
            if self.acoustic_factory:
                try:turn.acoustic_observer=self.acoustic_factory('wake' if turn.saw_wake else 'continuation')
                except Exception:logging.debug('[acoustic-observation] registration unavailable',exc_info=True)
            if self.arbitration_factory and turn.saw_wake and not turn.arbitration_attempted:
                turn.arbitration_attempted = True
                try:turn.arbitration_probe = self.arbitration_factory()
                except Exception:logging.debug('[speaker-shadow] initialization skipped',exc_info=True)
            if self.speech_stop:
                turn.decoder = self.av.CodecContext.create('flac', 'r')
                turn.decoder.parse(self.flac_header)
                turn.resampler = self.av.AudioResampler(format='fltp', layout='mono', rate=16000)
                from streaming_voice_activity import SpeechActivity
                turn.activity=SpeechActivity()
        turn.last_audio = now
        if turn.decoder:
            try:
                for packet in turn.decoder.parse(payload):
                    for audio_frame in turn.decoder.decode(packet):
                        turn.source_channels = len(audio_frame.layout.channels)
                        turn.source_sample_rate = audio_frame.sample_rate
                        # FLAC from Mini is stereo. Flattening its packed samples
                        # both warps speech and doubles the VAD sample clock.
                        # Let FFmpeg normalize channel count, format and rate,
                        # exactly as in the complete recording decoder.
                        for mono_frame in turn.resampler.resample(audio_frame):
                            pcm = mono_frame.to_ndarray().reshape(-1)
                            if self.arbitration_factory and turn.saw_wake and not turn.arbitration_attempted:
                                turn.arbitration_attempted = True
                                try:
                                    turn.arbitration_probe = self.arbitration_factory()
                                except Exception:
                                    logging.debug('[speaker-shadow] initialization skipped',exc_info=True)
                            trailing = turn.activity.feed(pcm)
                            if turn.arbitration_probe:
                                try:
                                    turn.arbitration_probe.feed(pcm,turn.activity.voiced and trailing < .25)
                                    turn.arbitration_probe.observe_audio(turn.activity)
                                except Exception:
                                    turn.arbitration_probe = None
                                    logging.debug('[speaker-shadow] observation skipped',exc_info=True)
                            if turn.activity.voiced:
                                turn.voiced = True
                                turn.last_voice = now - trailing
            except self.av.FFmpegError:
                logging.exception('[s3-offline] VAD decode failed')

    def receive_local(self, data):
        for event in self.local.receive_data(data):
            if isinstance(event, RequestReceived):
                self.turns[event.stream_id] = Turn(followup=self.voice_completed,
                                                   last_incoming=self.clock())
                # Send exactly once through the stateful HPACK/H2 implementation.
                self.local.send_headers(event.stream_id,
                    [(':status', '200'), ('content-type', 'application/grpc')])
                logging.info('[s3-offline] request stream=%s path=%s',
                             event.stream_id, dict(event.headers).get(':path'))
            elif isinstance(event, DataReceived):
                self.local.acknowledge_received_data(event.flow_controlled_length,
                                                     event.stream_id)
                turn = self.turns[event.stream_id]
                turn.last_incoming = self.clock()
                if turn.reset or turn.closing:
                    continue
                try:
                    for raw, parsed in turn.reader.feed(event.data):
                        numbers = [n for n, w, v in parsed]
                        if 116159442 in numbers:
                            turn.saw_init = True
                        if 62724734 in numbers:
                            turn.saw_wake = True
                            self.conversation_ended=False
                        audio = [v for n, w, v in parsed if n == 293101 and w == 2]
                        if (self.bootstrap_control_ack and not turn.saw_wake and not turn.last_audio
                                and not turn.processing and [(n, w) for n, w, v in parsed] == [(119658397, 2)]):
                            answer = make_bootstrap_ack(parsed[0][2], turn.sequence)
                            if answer is not None:
                                messages, turn.sequence = answer
                                self.pending[event.stream_id].append(('data', b''.join(messages)))
                                self._close(event.stream_id)
                                logging.info('[s3-offline] experimental bootstrap ACK stream=%s type=119658397',
                                             event.stream_id)
                                self._debug(event.stream_id, parsed)
                                break
                        if self.conversation_ended and audio and not turn.saw_wake:
                            self._control_end(event.stream_id,'conversation already ended')
                            break
                        if audio and not turn.saw_wake and not turn.continuation_audio:
                            turn.continuation_audio = True
                            logging.info('[s3-offline] audio without wake stream=%s followup=%s continuation_handler=%s',
                                         event.stream_id, turn.followup,
                                         self.on_continuation is not None)
                        capture_audio = turn.saw_wake or (turn.followup and self.on_continuation is not None)
                        if audio and capture_audio and not turn.processing:
                            if len(turn.captured) + len(raw) > self.max_capture_bytes:
                                self._close(event.stream_id, '8', 'capture limit exceeded')
                                break
                            turn.captured.extend(raw)
                            for value in audio:
                                for n, w, v in fields(value):
                                    if n == 1 and w == 2 and v:
                                        self._audio(turn, v)
                        elif not audio:
                            self._debug(event.stream_id, parsed)
                            logging.info('[s3-offline] client stream=%s fields=%s',
                                         event.stream_id, numbers)
                        if any(n == 3 and w == 0 and v == 1 for n, w, v in parsed):
                            if turn.last_audio:
                                self.finish(event.stream_id, 'client protobuf end marker')
                            elif not turn.processing:
                                self._control_end(event.stream_id, 'client protobuf end marker')
                except ValueError:
                    logging.exception('[s3-offline] malformed request')
                    self._close(event.stream_id, '3', 'malformed request')
            elif isinstance(event, StreamEnded):
                turn = self.turns[event.stream_id]
                turn.input_ended = True
                if turn.reader.pending:
                    self._close(event.stream_id, '3', 'truncated gRPC message')
                elif turn.last_audio:
                    self.finish(event.stream_id, 'client END_STREAM')
                else:
                    self._close(event.stream_id)
            elif isinstance(event, StreamReset):
                turn=self.turns.get(event.stream_id)
                logging.info('[s3-offline] stream_reset connection=%s stream=%s code=%s processing=%s',self.debug_connection,event.stream_id,event.error_code,bool(turn and turn.processing))
                if event.stream_id in self.turns:
                    self.turns[event.stream_id].reset = True
                self.pending.pop(event.stream_id, None)
            elif isinstance(event, ConnectionTerminated):
                logging.info('[s3-offline] peer_goaway connection=%s code=%s last_stream=%s',self.debug_connection,event.error_code,event.last_stream_id)
                self.dead = True

    def finish(self, stream, reason):
        turn = self.turns[stream]
        if turn.processing or turn.reset or turn.closing or not turn.last_audio:
            return
        if turn.arbitration_probe:
            try:turn.arbitration_probe.finish(diagnostics={
                'reason':reason,'capture_ms':round((self.clock()-turn.started)*1000,1),
                'transport_gap_ms':round((self.clock()-turn.last_audio)*1000,1),
                'decoded_ms':round(turn.activity.samples/16,1) if turn.activity is not None else 0,
                'channels':turn.source_channels,'input_ended':turn.input_ended,
                'grpc_pending_bytes':len(turn.reader.pending),'captured_bytes':len(turn.captured),
                'incoming_gap_ms':round((self.clock()-(turn.last_incoming or turn.last_audio))*1000,1)})
            except Exception:logging.debug('[speaker-shadow] final observation skipped',exc_info=True)
        turn.processing = True
        payload = bytes(turn.captured)
        request = len(payload).to_bytes(3, 'big') + b'\x00\x00' + stream.to_bytes(4, 'big') + payload
        server = self

        class OutputAdapter:
            closed = False

            def cancelled(self):return server.dead or turn.reset

            def end_conversation(self):
                server.output.put((stream,'conversation_end',None))

            def sendall(self, frame):
                if server.dead or turn.reset:
                    raise ConnectionError('Mini connection closed before worker output')
                if self.closed:
                    raise ValueError('worker output after trailers')
                if len(frame) < 9 or len(frame) != int.from_bytes(frame[:3], 'big') + 9:
                    raise ValueError('worker returned incomplete canonical frame')
                if int.from_bytes(frame[5:9], 'big') & 0x7fffffff != stream:
                    raise ValueError('worker returned wrong stream')
                if frame[3] == 0:
                    server.output.put((stream, 'data', frame[9:]))
                elif frame[3] == 1:
                    # Existing callback sends its terminal marker as synthetic HEADERS.
                    self.closed = True
                    server.output.put((stream, 'trailers', [('grpc-status', '0')]))
                else:
                    raise ValueError('unsupported worker output frame')

        adapter = OutputAdapter()
        adapter.capture_seconds = round(max(0, self.clock()-turn.started), 3)
        # Preserve receipt time through IPC/agent queues for cross-device speech
        # correlation; inference start time can be seconds later.
        adapter.capture_ended_at=time.time()-max(0,self.clock()-turn.last_audio)
        adapter.endpoint_diagnostics=turn.activity.diagnostics() if turn.activity is not None and callable(getattr(turn.activity,'diagnostics',None)) else {}
        adapter.arbitration_context=turn.arbitration_probe.context() if turn.arbitration_probe else None
        adapter.acoustic_context=None
        continuation = turn.followup and not turn.saw_wake
        callback = self.on_continuation if continuation else self.on_question
        def work():
            try:
                if turn.reset:
                    return
                if turn.acoustic_observer:
                    try:
                        turn.acoustic_observer.finish(turn.activity,adapter.capture_ended_at,continuation)
                        adapter.acoustic_context=turn.acoustic_observer.context()
                    except Exception:logging.debug('[acoustic-observation] descriptor unavailable',exc_info=True)
                if turn.arbitration_probe:
                    try:verdict=turn.arbitration_probe.permit()
                    except Exception:verdict={'action':'allow','reason':'coordinator_unavailable'}
                    if verdict.get('reason')=='different_audio_signature':logging.info('[speaker-arbitration] independent audio allowed stream=%s',stream)
                    if verdict.get('action')=='suppress':
                        from cast_offline_reference_sender import canonical_frame
                        adapter.end_conversation()
                        adapter.sendall(canonical_frame(0,stream,b'\x00\x00\x00\x00\x02\x08\x01'))
                        adapter.sendall(canonical_frame(1,stream,flags=5))
                        try:turn.arbitration_probe.record_suppression(verdict,stream,self.clock()-turn.started)
                        except Exception:logging.debug('[speaker-arbitration] metric skipped',exc_info=True)
                        logging.info('[speaker-arbitration] quiet loser stream=%s winner=%s reason=%s',stream,verdict.get('winner'),verdict.get('reason'))
                        return
                callback(request, adapter, stream, turn.sequence)
            except VoiceTurnCancelled:
                logging.info('[s3-offline] cancelled worker stream=%s',stream)
            except Exception:
                logging.exception('[s3-offline] callback failed stream=%s', stream)
            finally:
                if not adapter.closed and not server.dead and not turn.reset:
                    self.output.put((stream, 'trailers', [('grpc-status', '13'),
                                    ('grpc-message', 'local processing failed')]))
        logging.info('[s3-offline] finish stream=%s reason=%s bytes=%s continuation=%s',
                     stream, reason, len(payload), continuation)
        logging.info('[s3-timing] capture stream=%s elapsed_seconds=%.3f speech_tail_seconds=%s',
                     stream,self.clock()-turn.started,
                     round(self.clock()-turn.last_voice,3) if turn.voiced else None)
        if turn.activity is not None:
            logging.info('[s3-timing] vad stream=%s mono_audio_seconds=%.3f source_channels=%s source_sample_rate=%s speech_detected=%s',
                         stream, turn.activity.samples / 16000,
                         turn.source_channels, turn.source_sample_rate, turn.voiced)
        self.start_worker(work)

    def tick(self):
        now = self.clock()
        if any(t.last_audio and not (t.processing or t.reset or t.closing) for t in self.turns.values()):
            if self.endpoint_checked_at is None or now-self.endpoint_checked_at>=1:
                self.endpoint_checked_at=now
                try:
                    settings=load_speech_preferences(self.endpoint_root)
                    self.endpoint_settings={k:settings.get(k,self.endpoint_settings[k]) for k in self.endpoint_settings}
                except (OSError,ValueError):pass
        silence=self.endpoint_settings['speech_end_silence']
        endpoint_mode=self.endpoint_settings['speech_endpoint_mode']
        for stream, turn in list(self.turns.items()):
            background_end=False
            if endpoint_mode!='vad' and turn.activity is not None and not (turn.processing or turn.reset or turn.closing):
                candidate=getattr(turn.activity,'background_endpoint',None)
                if callable(candidate):background_end=bool(candidate(silence))
            if (self.conversation_ended and turn.saw_init and not turn.saw_wake
                    and not (turn.processing or turn.reset or turn.closing)):
                if not turn.control_started:turn.control_started=now
                elif now-turn.control_started>.5:self._control_end(stream,'conversation ended')
                continue
            if (self.control_config is not None and turn.followup and turn.saw_init
                    and not turn.saw_wake and not turn.last_audio
                    and not (turn.processing or turn.reset or turn.closing)):
                if not turn.control_started:
                    turn.control_started = now
                    timestamp = int(time.time() * 1000)
                    ping_body = b'\x28\x00' + _vi((29737259 << 3) | 2)
                    ping_value = b'\x08\x00\x10' + _vi(timestamp)
                    ping = _grpc(ping_body + _vi(len(ping_value)) + ping_value)
                    self.pending[stream].append(('data', ping + ping + self.control_config))
                    logging.info('[s3-offline] historical control config stream=%s', stream)
                elif now - turn.last_incoming >= self.control_idle_timeout or now - turn.control_started >= self.control_max_duration:
                    self._control_end(stream, 'bounded followup timeout')
            if turn.last_audio and not (turn.processing or turn.reset or turn.closing):
                if self.speech_stop and turn.saw_wake and not turn.voiced and now-turn.started>4.0:
                    self.finish(stream,'initial speech start timeout')
                elif turn.followup and not turn.saw_wake and not turn.voiced and now-turn.started>self.endpoint_settings['followup_idle_seconds']:
                    self.finish(stream,'followup silence limit')
                elif now - turn.last_audio > 0.8:
                    self.finish(stream, 'audio stopped')
                elif self.speech_stop and turn.voiced and now - turn.last_voice > silence and now - turn.started > 1.0:
                    self.finish(stream, 'speech followed by silence')
                elif self.speech_stop and endpoint_mode=='hybrid' and background_end and now-turn.started>1.0:
                    self.finish(stream,'speech faded into background')
                elif now - turn.started > self.capture_limit:
                    # A late follow-up may begin near the nominal listening
                    # limit. Let active speech finish, within a hard 15s bound.
                    active=self.speech_stop and turn.voiced and now-turn.last_voice<=silence
                    if not active or now-turn.started>=max(15,self.capture_limit):
                        self.finish(stream, 'capture time limit')
        while True:
            try:
                stream, kind, value = self.output.get_nowait()
            except queue.Empty:
                break
            turn = self.turns.get(stream)
            if turn is None or turn.reset or turn.closing:
                continue
            if kind == 'conversation_end':
                turn.end_conversation=True
                self.conversation_ended=True
                self.voice_completed=False
                for other_stream,other in self.turns.items():
                    if other_stream!=stream and not other.saw_wake and not other.processing:
                        self._control_end(other_stream,'conversation ended by command')
                continue
            if kind == 'trailers':
                turn.closing = True
            self.pending[stream].append((kind, value))
        for stream in list(self.pending):
            items = self.pending[stream]
            try:
                while items:
                    kind, value = items[0]
                    if kind == 'data':
                        count = min(len(value), self.local.local_flow_control_window(stream),
                                    self.local.max_outbound_frame_size)
                        if not count and value:
                            break
                        self.local.send_data(stream, value[:count])
                        if count < len(value):
                            items[0] = (kind, value[count:])
                            continue
                    else:
                        self.local.send_headers(stream, value, end_stream=True)
                        self.turns[stream].output_ended = True
                        if self.turns[stream].last_audio and not self.turns[stream].end_conversation:
                            self.voice_completed = True
                            if self.turns[stream].saw_wake:self.conversation_ended=False
                    items.popleft()
            except StreamClosedError:
                items.clear()
            if not items:
                self.pending.pop(stream, None)
        for stream, turn in list(self.turns.items()):
            if turn.reset or (turn.input_ended and turn.output_ended):
                self.turns.pop(stream, None)


def run_offline_s3(mini, on_question, flac_header, speech_stop=False,
                   capture_limit=5, idle_timeout=120, stop_event=None,
                   control_config=None, control_idle_timeout=3, debug_dir=None,
                   control_max_duration=5, on_continuation=None, bootstrap_control_ack=False, arbitration_speaker=None, arbitration_enabled=True,endpoint_root=None):
    """Serve one already accepted TLS connection, closing it on return.

    No socket creation, DNS resolution or outbound TLS exists in this module.
    A callback may have its own network behavior (DeepSeek/Cast).
    """
    arbitration_factory = None
    acoustic_factory = None
    try:
        if arbitration_enabled:
            from speaker_arbitration import factory
            arbitration_app=Path(__file__).resolve().parent
            factory(arbitration_app,speaker_id=arbitration_speaker)  # Warm the reporter outside audio capture.
            def arbitration_factory():
                current=factory(arbitration_app,speaker_id=arbitration_speaker)
                return current() if current else None
    except Exception:
        logging.debug('[speaker-shadow] diagnostics unavailable',exc_info=True)
    try:
        if arbitration_enabled:
            from acoustic_utterance import factory as make_acoustic_observer
            acoustic_app=Path(__file__).resolve().parent
            make_acoustic_observer(acoustic_app,speaker_id=arbitration_speaker)
            def acoustic_factory(source):
                current=make_acoustic_observer(acoustic_app,speaker_id=arbitration_speaker)
                return current(source) if current else None
    except Exception:
        logging.debug('[acoustic-observation] unavailable',exc_info=True)
    server = OfflineS3(flac_header, on_question, speech_stop, capture_limit,
                       control_config=control_config,
                       control_idle_timeout=control_idle_timeout, debug_dir=debug_dir,
                       control_max_duration=control_max_duration,
                       on_continuation=on_continuation,
                       bootstrap_control_ack=bootstrap_control_ack,
                       arbitration_factory=arbitration_factory,endpoint_root=endpoint_root,acoustic_factory=acoustic_factory)
    last_activity = time.monotonic()
    connection_started = last_activity
    reason = 'server_dead'
    logging.info('[s3-offline] START connection=%s idle_timeout=%s capture_limit=%s control_max_duration=%s',
                 server.debug_connection, idle_timeout, capture_limit, control_max_duration)
    try:
        mini.settimeout(3)
        while not server.dead:
            if stop_event and stop_event.is_set():
                reason = 'stop'
                break
            if idle_timeout and time.monotonic() - last_activity > idle_timeout:
                reason = 'idle_timeout'
                break
            server.tick()
            outgoing = server.local.data_to_send()
            if outgoing:
                mini.sendall(outgoing)
            ready = [mini] if getattr(mini, 'pending', lambda: 0)() else select.select([mini], [], [], 0.05)[0]
            if ready:
                incoming = mini.recv(65536)
                if not incoming:
                    reason = 'peer_eof'
                    break
                last_activity = time.monotonic()
                server.receive_local(incoming)
    except Exception as error:
        reason = 'exception:' + type(error).__name__
        raise
    finally:
        server.dead=True
        try:
            mini.close()
        finally:
            now = time.monotonic()
            logging.info('[s3-offline] END connection=%s reason=%s duration=%.3fs inbound_idle=%.3fs streams=%s',
                         server.debug_connection, reason, now - connection_started,
                         now - last_activity, len(server.turns))
