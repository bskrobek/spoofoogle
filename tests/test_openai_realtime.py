import base64
import json
import unittest
from unittest.mock import Mock, patch

import numpy as np
from openai_realtime import RealtimeTurn
from voice_agent_budget import VoiceTurnCancelled


def done(*calls):
    return {"type": "response.done", "response": {"status": "completed", "output": list(calls)}}


CALL = {"type": "function_call", "name": "home_assistant", "call_id": "id"}
REPLY = [{"type": "response.output_audio.delta", "delta": "AQA="},
         {"type": "response.output_audio_transcript.delta", "delta": "Hello"}, done()]


@patch("openai_realtime.instruction", lambda root: "Speak English.")
class SessionTest(unittest.TestCase):
    def setUp(self):
        self.socket = Mock()
        self.turn = RealtimeTurn(".", np.zeros(3200))

    def run_events(self, events):
        self.socket.recv.side_effect = map(json.dumps, [{"type": "session.updated"}, *events])
        return self.turn.exchange(self.socket, "Lights?", [
            {"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}])

    def sent(self):
        return [json.loads(c.args[0]) for c in self.socket.send.call_args_list]

    def test_audio_and_history(self):
        self.assertEqual(self.run_events(REPLY), "Hello")
        self.assertEqual(self.turn.audio, b"\x01\0")
        events = self.sent()
        self.assertEqual(events[2]["item"]["content"][0]["type"], "output_text")
        self.assertEqual(sum(len(base64.b64decode(e["audio"])) for e in events
                             if "audio" in e), 9600)
        self.assertEqual(events[-2]["type"], "input_audio_buffer.commit")

    @patch("openai_realtime.answer", return_value="Off")
    def test_delegate_once(self, delegate):
        self.run_events([done(CALL), *REPLY])
        delegate.assert_called_once()
        self.assertEqual(delegate.call_args.args[0], "Lights?")
        self.assertEqual(self.sent()[-2]["item"]["output"], "Off")

    @patch("openai_realtime.answer", return_value="Off")
    def test_no_replay(self, delegate):
        with self.assertRaises(ValueError):
            self.run_events([done(CALL), done(CALL)])
        delegate.assert_called_once()

    def test_no_partial_delivery(self):
        with self.assertRaises(RuntimeError):
            self.run_events([REPLY[0], {"type": "error"}])
        with self.assertRaises(ValueError):
            self.run_events([done()])

    @patch("openai_realtime.check_cancelled", side_effect=VoiceTurnCancelled)
    def test_cancel_before_sending(self, cancel):
        with self.assertRaises(VoiceTurnCancelled):
            self.run_events(REPLY)
        self.socket.send.assert_not_called()
