"""Small runtime preferences shared by the agent and authenticated panel."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
DEFAULTS={'reasoning_effort':'low','reply_style':'concise','cli_model':'','assistant_name':'Spoofoogle','grammatical_gender':'neutral','temperature_unit':'celsius','time_format':'24h','timezone':'server'}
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
    name=result['assistant_name']
    if not isinstance(name,str) or not 1<=len(name.strip())<=60 or any(ord(c)<32 for c in name):raise ValueError('Invalid assistant name')
    result['assistant_name']=name.strip()
    if result['grammatical_gender'] not in ('neutral','feminine','masculine'):raise ValueError('Invalid grammatical gender')
    if result['temperature_unit'] not in ('celsius','fahrenheit'):raise ValueError('Invalid temperature unit')
    if result['time_format'] not in ('12h','24h'):raise ValueError('Invalid time format')
    zone=result['timezone']
    if not isinstance(zone,str) or len(zone)>80:raise ValueError('Invalid timezone')
    if zone!='server':
        from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
        try:ZoneInfo(zone)
        except (ValueError,ZoneInfoNotFoundError):raise ValueError('Invalid timezone') from None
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
