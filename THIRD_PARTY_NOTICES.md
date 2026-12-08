# Third-party components

The MIT license covers original Spoofoogle code. It does not relicense dependencies, model weights, firmware, public CA certificates, or third-party assets. Dependencies are installed separately; model weights and private keys are not part of this source distribution.

- Piper runtime (`piper-tts`, OHF-Voice/piper1-gpl): GPL-3.0. Its source, license and distribution obligations remain separate from this project's MIT license. https://github.com/OHF-Voice/piper1-gpl
- Piper voices: downloaded separately from rhasspy/piper-voices at the revision recorded in `app/piper_catalog.json`. Each voice has its own model card and dataset/license conditions. The downloader saves the selected MODEL_CARD alongside the weights. Read that card before redistributing a voice. https://huggingface.co/rhasspy/piper-voices
- faster-whisper: MIT; CTranslate2: MIT; original Whisper: MIT. Model provenance and downloaded file hashes are stored in SOURCE.json. https://github.com/SYSTRAN/faster-whisper and https://github.com/openai/whisper
- Python libraries are listed in `linux/requirements.txt`; their installed distribution metadata contains applicable licenses. This file is not a replacement for their license texts when distributing installed dependencies.
- Acorn: MIT. Playwright: Apache-2.0. Both are development-only dependencies. Browser binaries retain their upstream licenses and are not shipped.
- Public TLS CA certificates in app/public_tls retain their issuers' terms. The compatibility mechanism uses a known revoked intermediate and depends on firmware behavior; see SECURITY.md. No CA or device private keys are included in the public source.
- Protocol templates under app/assets are interoperability fixtures. `speech_template_manifest.json` describes the generated silence and removal of original speech text. They are not Google firmware or a license to Google services.

Spoofoogle is an independent interoperability project, not affiliated with Google. Google Home, Nest and other product names belong to their respective owners.
