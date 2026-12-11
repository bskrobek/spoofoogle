"""Check English translations for literal backend errors and dashboard status messages."""
import ast,json,re
from pathlib import Path
root=Path(__file__).resolve().parents[1]
catalog=json.loads((root/'app/locales/ui.en.json').read_text(encoding='utf-8'))
polish=re.compile(r'[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]|\b(?:Brak|Nie|Wybierz|Zapisz|Podaj|Najpierw|Ustawienia|Trwa|Oczekiwanie|Dodaj|Zainstaluj)\b')
missing={}
def check(value,path,line):
 if not isinstance(value,ast.Constant) or not isinstance(value.value,str):return
 text=' '.join(value.value.split())
 if polish.search(text) and text not in catalog:missing.setdefault(text,[]).append(str(path.relative_to(root))+':'+str(line))
for path in sorted((root/'app').glob('*.py')):
 tree=ast.parse(path.read_text(encoding='utf-8-sig'))
 for node in ast.walk(tree):
  if path.name in ('speaker_setup.py','speaker_ha_binding.py','local_room_ha.py') and isinstance(node,ast.Assign) and isinstance(node.value,ast.Dict) and any(isinstance(target,ast.Name) and target.id in ('MESSAGES','ERRORS','BINDING_MESSAGES') for target in node.targets):
   for value in node.value.values:check(value,path,node.lineno)
  if isinstance(node,ast.Raise) and isinstance(node.exc,ast.Call):
   for value in node.exc.args:check(value,path,node.lineno)
  if isinstance(node,ast.Dict):
   for key,value in zip(node.keys,node.values):
    if isinstance(key,ast.Constant) and key.value in ('message','status_label','label','hint','reason'):check(value,path,node.lineno)
  if isinstance(node,ast.Call):
   for keyword in node.keywords:
    if keyword.arg in ('message','status_label','hint'):check(keyword.value,path,node.lineno)
print(json.dumps({'missing':missing,'checked_python_files':len(list((root/'app').glob('*.py')))},ensure_ascii=False))
raise SystemExit(bool(missing))
