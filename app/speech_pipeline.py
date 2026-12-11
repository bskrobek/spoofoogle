"""Route recognized speech to local commands, Home Assistant and the selected AI backend.

Does not change ARP, DNS, TLS or device configuration.
"""
import json
from pathlib import Path
from speech_system_messages import message as system_message

ROOT = Path(__file__).parent


def confident_general_question(question):
    """Only explicit general questions may skip retry, after HA no-match."""
    import re
    import unicodedata
    text = ''.join(c for c in unicodedata.normalize('NFKD', question.lower().replace('ł', 'l'))
                   if not unicodedata.combining(c))
    words = re.findall(r'[a-z0-9]+', text)
    home = ('wlacz', 'wylacz', 'zapal', 'zgas', 'ustaw', 'nastaw', 'otw', 'zamkn',
            'sciem', 'rozjas', 'swiatl', 'lamp', 'oswietl', 'temperatur', 'wilgot',
            'czuj', 'ogrzew', 'termost', 'rolet', 'zaluz', 'gniazd', 'drzwi',
            'bram', 'wentyl', 'klimat', 'odkurz', 'glosn', 'telewiz', 'timer',
            'minutnik', 'alarm', 'dom', 'mieszkan', 'pokoj', 'pokoju', 'gabine',
            'kuch', 'salon', 'sypial', 'lazien', 'garaz', 'balkon', 'ogrod')
    if any(w.startswith(home) for w in words):
        return False
    normalized = ' '.join(words)
    number = r'(?:[0-9]+|zero|jeden|jedna|dwa|dwie|trzy|cztery|piec|szesc|siedem|osiem|dziewiec|dziesiec)'
    if re.fullmatch(r'ile (?:jest|to jest|to|wynosi) ' + number +
                    r' (?:plus|minus|razy|podzielone przez) ' + number, normalized):
        return True
    return len(words) >= 4 and bool(re.match(
        r'^(?:dlaczego |kim (?:jest|byl|byla) |co (?:to jest|oznacza) |wyjasnij (?:czym|dlaczego) )',
        normalized))


def short_unresolved_action(question):
    import re
    from conversation_end import normalize
    words=normalize(question).split()
    if not words or len(words)>6:return False
    if any(w in words for w in ('i','oraz','jesli','gdy','potem','nastepnie')):return False
    if words[0]=='prosze':words=words[1:]
    return bool(words and re.fullmatch(r'wlacz|wylacz|ustaw|nastaw|otworz|zamknij|zapal|zgas|anuluj|zatrzymaj',words[0]))

def answer(question, history=None, retry_transcription=None):
    from ha_catalog_sync import handle as handle_sync
    sync_response=handle_sync(question,ROOT)
    if sync_response is not None:return sync_response
    from local_music import handle as handle_music
    music_response=handle_music(question,ROOT)
    if music_response is not None:return music_response
    from mini_timers import handle as handle_timer
    timer_response=handle_timer(question,root=ROOT)
    if timer_response is not None:return timer_response
    from ha_local_assist import handle
    outcome={}
    kwargs={'outcome':outcome}
    local_response = handle(question, history=history, root=ROOT, **kwargs)
    if local_response is not None:
        return local_response
    # Only an explicit no-match with no successful/failed actions permits retry.
    # Disabled/unavailable HA and ambiguous dispatch failures never enter here.
    if (retry_transcription is not None and outcome.get('route')=='fallback'
            and not confident_general_question(question)):
        candidate=retry_transcription()
        if isinstance(candidate,str) and candidate.strip():
            candidate=candidate.strip()
            from local_voice_commands import matches
            if matches(ROOT,'conversation_end',candidate):return ''
            if candidate!=question:
                question=candidate
                sync_response=handle_sync(question,ROOT)
                if sync_response is not None:return sync_response
                timer_response=handle_timer(question,root=ROOT)
                if timer_response is not None:return timer_response
                local_response=handle(question,history=history,root=ROOT)
                if local_response is not None:return local_response
    if outcome.get('route')=='fallback' and short_unresolved_action(question):
        return system_message(ROOT,'Nie rozpoznałam polecenia lub urządzenia. Powtórz je dokładniej.')
    path=ROOT/'assistant_backend.json'
    backend=json.loads(path.read_text(encoding='utf-8-sig')).get('backend','deepseek') if path.exists() else 'deepseek'
    if backend=='openai':
        from openai_api_backend import answer as api_answer
        return api_answer(question,history=history)
    if backend=='codex':
        from codex_backend import answer as codex_answer
        return codex_answer(question,history=history)
    if backend!='deepseek':
        raise ValueError('Unknown assistant backend')
    return _deepseek_answer(question,history=history)


def _deepseek_answer(question,history=None):
    from openai_api_backend import answer as api_answer,history_messages
    history_messages(history)
    return api_answer(question,history=history,backend='deepseek')


if __name__ == '__main__':
    raise SystemExit('This is an internal voice-routing module. Start Spoofoogle through its dashboard and managed services.')
