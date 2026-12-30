import io
import os
import unittest
import wave
from unittest.mock import patch

import numpy as np
from openai import OpenAIError

from openai_stt import transcribe


@patch("openai_stt.credentials", return_value="test")
@patch("openai.OpenAI")
@patch.dict(os.environ, {"SPOOFOOGLE_STT": "openai"})
class TranscriptionTest(unittest.TestCase):
    def test_audio(self, client, key):
        call = client.return_value.__enter__.return_value.audio.transcriptions.create
        call.return_value.text = " światło "
        self.assertEqual(transcribe(".", np.array([-2., 0., 2.]), "pl"), "światło")
        args = call.call_args.kwargs
        self.assertEqual(args["language"], "pl")
        with wave.open(io.BytesIO(args["file"][1])) as wav:
            self.assertEqual(wav.getparams()[:4], (1, 2, 16000, 3))
            self.assertEqual(wav.readframes(3), b"\x01\x80\0\0\xff\x7f")

    def test_fallback(self, client, key):
        call = client.return_value.__enter__.return_value.audio.transcriptions.create
        call.side_effect = OpenAIError("offline")
        self.assertIsNone(transcribe(".", np.zeros(32), None))
        self.assertNotIn("language", call.call_args.kwargs)

    def test_private_default(self, client, key):
        os.environ.pop("SPOOFOOGLE_STT")
        self.assertIsNone(transcribe(".", None, None))
        key.assert_not_called()
        client.assert_not_called()
