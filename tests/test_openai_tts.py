import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from openai import OpenAIError

from openai_tts import speak


@patch("openai_tts.credentials", return_value="test")
@patch("openai.OpenAI")
@patch.dict(os.environ, {"SPOOFOOGLE_TTS": "openai", "SPOOFOOGLE_TTS_VOICE": "ash"})
class SynthesisTest(unittest.TestCase):
    def test_voice_and_format(self, client, key):
        call = client.return_value.__enter__.return_value.audio.speech.create
        call.return_value.content = bytes(4800)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audio.wav"
            self.assertEqual(speak(".", "Hello", path), "openai/ash")
            self.assertEqual(call.call_args.kwargs["response_format"], "pcm")
            self.assertEqual(call.call_args.kwargs["voice"], "ash")
            with wave.open(str(path)) as wav:
                self.assertEqual(wav.getparams()[:4], (1, 2, 24000, 2400))

    def test_fallback(self, client, key):
        call = client.return_value.__enter__.return_value.audio.speech.create
        call.return_value.content = b"x"
        self.assertIsNone(speak(".", "Hello", None))
        call.side_effect = OpenAIError("offline")
        self.assertIsNone(speak(".", "Hello", None))

    def test_private_default(self, client, key):
        os.environ.pop("SPOOFOOGLE_TTS")
        self.assertIsNone(speak(".", "Hello", None))
        client.assert_not_called()
        key.assert_not_called()
