"""Read observation summaries without exporting acoustic feature vectors."""
import argparse,json,sys
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
args=parser.parse_args();sys.path.insert(0,str(args.root/'app'))
from acoustic_utterance import snapshot
from panel_data import read_json
result=snapshot(args.root/'app')
names={p.stem:read_json(p,{}).get('name',p.stem) for p in (args.root/'runtime/device_profiles').glob('*.json')}
for turn in result['turns']:turn['name']=names.get(turn['speaker'],turn['speaker'])
print(json.dumps(result,ensure_ascii=False,indent=2))
