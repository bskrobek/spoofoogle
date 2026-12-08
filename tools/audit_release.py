"""Audit an allowlisted source export without reading a live installation."""
import argparse,hashlib,json,re,sys
from pathlib import Path
sys.dont_write_bytecode=True  # Auditing an export must not create cache files inside it.
from build_source import selected_files
from audit_fixture_privacy import fixture_problems
BLOCKED={'runtime','logs','models','.venv','.git','.codex','node_modules','certs','recordings','transcripts','device_bootstrap','bootstrap_replies'}
PATTERNS={
 'private_key':rb'-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----',
 'api_credential':rb'\bsk-(?:proj-)?[A-Za-z0-9_-]{40,}',
 'jwt_credential':rb'\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{15,}',
}

def audit(root,denylist=None):
 root=Path(root).resolve();problems=[];files=list(selected_files(root));allowed={name.as_posix() for name,_ in files}
 forbidden=[]
 if denylist:forbidden=[line.strip().encode() for line in Path(denylist).read_text(encoding='utf-8-sig').splitlines() if line.strip()]
 for path in sorted(root.rglob('*')):
  name=path.relative_to(root).as_posix()
  if path.is_symlink():problems.append({'path':name,'reason':'symlink'});continue
  if any(part in BLOCKED for part in path.relative_to(root).parts):
   if path.is_dir() and path.name in BLOCKED:problems.append({'path':name,'reason':'installation_directory'})
   continue
  if path.is_file() and name not in allowed and name not in ('SOURCE_MANIFEST.json','RELEASE_AUDIT.json'):
   problems.append({'path':name,'reason':'outside_export_allowlist'})
 for name,data in files:
  for category,pattern in PATTERNS.items():
   if re.search(pattern,data):problems.append({'path':name.as_posix(),'reason':category})
  if any(value.lower() in data.lower() for value in forbidden):problems.append({'path':name.as_posix(),'reason':'private_identifier'})
  for match in re.finditer(rb'(?i)\b(?:[a-f0-9]{2}:){5}[a-f0-9]{2}\b',data):
   value=match.group().decode().lower()
   if value not in ('00:00:00:00:00:00','ff:ff:ff:ff:ff:ff') and not int(value[:2],16)&2:problems.append({'path':name.as_posix(),'reason':'non_synthetic_mac'})
 problems.extend(fixture_problems(root))
 manifest_path=root/'SOURCE_MANIFEST.json'
 if manifest_path.exists():
  try:
   manifest=json.loads(manifest_path.read_text(encoding='utf-8-sig'))
   actual={name.as_posix():{'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()} for name,data in files}
   recorded={row['path']:{'bytes':row['bytes'],'sha256':row['sha256']} for row in manifest}
   if actual!=recorded:problems.append({'path':'SOURCE_MANIFEST.json','reason':'manifest_mismatch'})
  except (ValueError,TypeError,KeyError):problems.append({'path':'SOURCE_MANIFEST.json','reason':'invalid_manifest'})
 required=['LICENSE','THIRD_PARTY_NOTICES.md','README.md','README.pl.md','install.sh','app/piper_catalog.json','app/locales/ui.en.json','app/panel/i18n_catalog.js']
 for name in required:
  if name not in allowed:problems.append({'path':name,'reason':'required_source_missing'})
 return {'ok':not problems,'files':len(files),'problems':problems,'model_weights_included':False,'private_identifier_check':bool(forbidden)}

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('source',type=Path);parser.add_argument('--denylist',type=Path)
 args=parser.parse_args();result=audit(args.source,args.denylist);print(json.dumps(result,indent=2));sys.exit(0 if result['ok'] else 1)
