"""Check every user-facing speaker status/health message without importing the app."""
import argparse,ast,itertools,json,re
from pathlib import Path

def _variants(node):
 if isinstance(node,ast.Constant) and isinstance(node.value,str):return [node.value]
 if isinstance(node,ast.IfExp):return _variants(node.body)+_variants(node.orelse)
 if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Add):return [a+b for a,b in itertools.product(_variants(node.left),_variants(node.right))]
 if isinstance(node,ast.JoinedStr):
  pieces=[_variants(item) for item in node.values];return [''.join(parts) for parts in itertools.product(*pieces)]
 return ['\0']

def _runtime_label(target):
 if not isinstance(target,ast.Subscript):return False
 key=target.slice
 if isinstance(key,ast.Index):key=key.value
 return isinstance(key,ast.Constant) and key.value=='runtime_status_label'

def required_messages(root):
 root=Path(root);required=set()
 def add(node):
  for value in _variants(node):
   if not re.search('[A-Za-ząćęłńóśźżĄĆĘŁŃÓŚŹŻ]',value):continue
   index=iter(range(30));value=re.sub('\x00',lambda match:'{'+str(next(index))+'}',value)
   required.add(re.sub(r'\s+',' ',value).strip())
 for name in ('speaker_health.py','speaker_registry.py'):
  tree=ast.parse((root/'app'/name).read_text(encoding='utf-8-sig'))
  for node in ast.walk(tree):
   if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='add' and len(node.args)>1:add(node.args[1])
   if isinstance(node,ast.Assign):
    if isinstance(node.value,ast.Dict) and any(isinstance(target,ast.Name) and target.id in ('STATUS_LABELS','labels') for target in node.targets):
     for value in node.value.values:add(value)
    if any(_runtime_label(target) for target in node.targets):add(node.value)
 return required

def check(root):
 root=Path(root);catalog=json.loads((root/'app/locales/ui.en.json').read_text(encoding='utf-8'))
 required=required_messages(root);return {'required':len(required),'missing':sorted(key for key in required if not isinstance(catalog.get(key),str) or not catalog[key].strip())}

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);args=parser.parse_args()
 report=check(args.root);print(json.dumps(report,ensure_ascii=False,indent=2));raise SystemExit(bool(report['missing']))
