"""Match an entire standalone utterance, never a keyword inside a question."""
import re,unicodedata
import json
from pathlib import Path
DEFAULT_PHRASES=json.loads((Path(__file__).parent/'assets/local_commands/pl.json').read_text(encoding='utf-8-sig'))['phrases']['conversation_end']

def normalize(text):
    # Fold Turkish dotless i with i so uppercase ASCII I and lowercase ı match.
    text=''.join(c for c in unicodedata.normalize('NFKD',text.casefold().replace('ł','l').replace('ı','i')) if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+',text))
def matches(text,phrases=DEFAULT_PHRASES):
    if not isinstance(text,str):return False
    normalized=normalize(text)
    if not normalized:return False
    # Repeated standalone commands still end the conversation. Extra words do not.
    return any(normalized==' '.join([phrase]*count)
        for phrase in {normalize(p) for p in phrases} if phrase
        for count in range(1,5))
