"""Optional transcription after local VAD. Never send audio unless explicitly enabled."""
import io
import logging
import os
import wave

import numpy as np

from ai_backend_settings import credentials


def transcribe(root, pcm, language):
    """Return None to use local Whisper. Empty text is a valid silent turn."""
    if os.getenv("SPOOFOOGLE_STT") != "openai":
        return None
    key = credentials(root, "openai")
    if not key:
        return None
    from openai import OpenAI, OpenAIError

    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes((np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes())
    try:
        with OpenAI(api_key=key, base_url="https://api.openai.com/v1",
                    timeout=10, max_retries=0) as client:
            response = client.audio.transcriptions.create(
                file=("utterance.wav", audio.getvalue(), "audio/wav"),
                model=os.getenv("SPOOFOOGLE_STT_MODEL", "gpt-4o-transcribe"),
                **({"language": language} if language else {}),
            )
            if isinstance(response.text, str):
                return response.text.strip()
    except (OpenAIError, ValueError, AttributeError):
        logging.warning("OpenAI transcription unavailable, using local Whisper")
    return None
