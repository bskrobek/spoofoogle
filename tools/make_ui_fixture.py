import argparse,json,sys,tempfile,os
from pathlib import Path
from unittest.mock import patch
parser=argparse.ArgumentParser(description='Create synthetic browser fixtures; no real devices required')
parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
source=Path(__file__).resolve().parents[1];sys.path.insert(0,str(source/'app'))
with tempfile.TemporaryDirectory() as temporary:
    os.environ['HOME']=temporary
    from panel_data import snapshot
    root=Path(temporary)/'app';root.mkdir()
    with patch('speaker_panel.services',return_value={'mini-panel.service':{'state':'active','memory_bytes':0}}):
        empty=snapshot(root)
        (root/'panel_devices.json').write_text(json.dumps({'scanned_at':1,'devices':[{'id':'synthetic-gen1','name':'Test <img src=x onerror=alert(1)>','model':'Google Home Mini','ip':'10.42.0.32','port':8009},{'id':'synthetic-gen2','name':'Second speaker','model':'Google Nest Mini','ip':'10.42.0.33','port':8009}]}))
        devices=snapshot(root)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({'empty':empty,'devices':devices}))
