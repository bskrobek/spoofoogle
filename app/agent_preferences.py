"""Small runtime preferences shared by the agent and authenticated panel."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
DEFAULTS={'reasoning_effort':'low','reply_style':'concise','cli_model':''}
def load(root=ROOT):
    path=Path(root)/'agent_preferences.json'
    if not path.exists():return dict(DEFAULTS)
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    return validate(data)
def validate(data):
    if not isinstance(data,dict) or set(data)-set(DEFAULTS):raise ValueError('Unknown agent preference')
    result={**DEFAULTS,**data}
    if result['reasoning_effort'] not in ('low','medium','high'):raise ValueError('Invalid reasoning effort')
    if result['reply_style'] not in ('concise','normal'):raise ValueError('Invalid reply style')
    import re
    if not isinstance(result['cli_model'],str) or (result['cli_model'] and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}',result['cli_model'])):raise ValueError('Invalid CLI model')
    return result


def selected_model(root=ROOT):
    path=Path(root)/'assistant_backend.json'
    try:shared=json.loads(path.read_text(encoding='utf-8-sig')).get('codex',{})
    except (OSError,ValueError):shared={}
    configured=shared['model'] if 'model' in shared else load(root).get('cli_model')
    if configured:return configured
    import tomllib
    path=Path.home()/'.codex/config.toml'
    try:value=tomllib.loads(path.read_text(encoding='utf-8')).get('model')
    except (OSError,ValueError):return None
    return value if isinstance(value,str) and value.strip() else None
