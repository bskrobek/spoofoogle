"""One bounded Realtime WebSocket per native utterance, after local routing."""
import base64
import json
import os
import time
from urllib.parse import urlencode

import numpy as np

from ai_backend_settings import credentials
from openai_api_backend import answer, history_messages
from speech_languages import instruction
from voice_agent_budget import check_cancelled, VOICE_BUDGET_SECONDS


def audio_frames(pcm):
    # The native capture is mono float32 at 16 kHz. Realtime PCM is 24 kHz.
    count = len(pcm) * 3 // 2
    samples = np.interp(np.arange(count) * (2 / 3), np.arange(len(pcm)), pcm)
    data = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    for start in range(0, len(data), 4800):
        yield base64.b64encode(data[start:start + 4800]).decode("ascii")


class RealtimeTurn:
    def __init__(self, root, pcm):
        self.root = root
        self.pcm = pcm
        self.audio = bytearray()
        self.voice = os.getenv("SPOOFOOGLE_REALTIME_VOICE", "marin")

    def __call__(self, question, history):
        from websockets.sync.client import connect

        key = credentials(self.root, "openai")
        if not key:
            raise RuntimeError("Missing OpenAI key")
        model = os.getenv("SPOOFOOGLE_REALTIME_MODEL", "gpt-realtime")
        url = "wss://api.openai.com/v1/realtime?" + urlencode({"model": model})
        with connect(url, additional_headers={"Authorization": "Bearer " + key},
                     open_timeout=5, close_timeout=1) as socket:
            return self.exchange(socket, question, history)

    def exchange(self, socket, question, history):
        deadline = time.monotonic() + VOICE_BUDGET_SECONDS

        def remaining():
            check_cancelled()
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise TimeoutError("Realtime turn timed out")
            return seconds

        def send(kind, **fields):
            remaining()
            socket.send(json.dumps(dict(type=kind, **fields)))

        def receive():
            while True:
                try:
                    event = json.loads(socket.recv(timeout=min(0.25, remaining())))
                except TimeoutError:
                    remaining()
                    continue
                if event["type"] == "error":
                    raise RuntimeError("Realtime event rejected")
                return event

        fmt = {"type": "audio/pcm", "rate": 24000}
        send("session.update", session={
            "type": "realtime", "output_modalities": ["audio"],
            "audio": {"input": {"format": fmt, "turn_detection": None},
                      "output": {"format": fmt, "voice": self.voice}},
            "instructions": instruction(self.root) + " Reply briefly. For any home question "
                "or action call home_assistant once and report only its result.",
            "tools": [{"type": "function", "name": "home_assistant",
                       "description": "Handle the current spoken home request.",
                       "parameters": {"type": "object", "properties": {},
                                      "additionalProperties": False}}],
        })
        while receive()["type"] != "session.updated":
            pass
        for item in history_messages(history):
            kind = "output_text" if item["role"] == "assistant" else "input_text"
            send("conversation.item.create", item={"type": "message", "role": item["role"],
                 "content": [{"type": kind, "text": item["content"]}]})
        for frame in audio_frames(self.pcm):
            send("input_audio_buffer.append", audio=frame)
        send("input_audio_buffer.commit")
        send("response.create")
        delegated = False
        transcript = []
        while True:
            event = receive()
            kind = event["type"]
            if kind == "response.output_audio.delta":
                self.audio.extend(base64.b64decode(event["delta"], validate=True))
                if len(self.audio) > 48000 * 120:
                    raise ValueError("Reply too long")
            elif kind == "response.output_audio_transcript.delta":
                transcript.append(event["delta"])
            elif kind == "response.done":
                response = event["response"]
                if response["status"] != "completed":
                    raise RuntimeError("Incomplete Realtime response")
                calls = [x for x in response["output"] if x["type"] == "function_call"]
                if not calls:
                    text = "".join(transcript).strip()
                    if not text or not self.audio or len(self.audio) % 2:
                        raise ValueError("Missing transcript or invalid audio")
                    return text
                if delegated or len(calls) != 1 or calls[0]["name"] != "home_assistant":
                    raise ValueError("Unexpected Realtime call")
                # Never accept model-supplied commands or replay a failed action.
                remaining()
                delegated = True
                self.audio.clear()
                transcript.clear()
                result = answer(question, history=history, backend="openai")
                send("conversation.item.create", item={"type": "function_call_output",
                     "call_id": calls[0]["call_id"], "output": result})
                send("response.create", response={"tool_choice": "none"})
