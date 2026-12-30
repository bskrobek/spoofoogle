"""Optional buffered speech synthesis for native voice replies."""
import logging
import os
import wave

from ai_backend_settings import credentials


def enabled():
    return os.getenv("SPOOFOOGLE_TTS") == "openai"


def speak(root, text, path):
    """Return a voice label on success, otherwise let the local worker speak."""
    if not enabled() or not text.strip():
        return None
    key = credentials(root, "openai")
    if not key:
        return None
    from openai import OpenAI, OpenAIError

    voice = os.getenv("SPOOFOOGLE_TTS_VOICE", "coral")
    try:
        with OpenAI(api_key=key, base_url="https://api.openai.com/v1",
                    timeout=12, max_retries=0) as client:
            pcm = client.audio.speech.create(
                model=os.getenv("SPOOFOOGLE_TTS_MODEL", "gpt-4o-mini-tts"),
                voice=voice, input=text, response_format="pcm",
            ).content
        if not pcm or len(pcm) % 2:
            raise ValueError("Invalid PCM")
    except (OpenAIError, ValueError):
        logging.warning("OpenAI synthesis unavailable, using local speech")
        return None

    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(pcm)
    return "openai/" + voice
