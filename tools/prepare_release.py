"""Prepare matching release version files locally; does not commit, tag or publish."""
import argparse,hashlib,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from release_updates import version_key
from build_source import selected_files

def validate_versions(source,target):
    source=Path(source);version_key(target)
    if (source/'VERSION').read_text(encoding='utf-8-sig').strip()!=target:raise ValueError('VERSION must match the release tag')
    for name in ('package.json','package-lock.json'):
        data=json.loads((source/name).read_text(encoding='utf-8-sig'))
        if data.get('version')!=target:raise ValueError(name+' version mismatch')
        if name=='package-lock.json' and data.get('packages',{}).get('',{}).get('version')!=target:raise ValueError('Package lock root version mismatch')
    html=(source/'app/panel/index.html').read_text(encoding='utf-8-sig')
    if '<b id="panel-version">'+target+'</b>' not in html:raise ValueError('Panel version mismatch')

def prepare(source,target):
    source=Path(source);version_key(target)
    if target.startswith('v'):raise ValueError('Use the version without v')
    # Read and validate all editable inputs before making changes.
    edits={}
    for name in ('package.json','package-lock.json'):
        data=json.loads((source/name).read_text(encoding='utf-8-sig'));data['version']=target
        if name=='package-lock.json':data['packages']['']['version']=target
        edits[name]=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    html=(source/'app/panel/index.html').read_text(encoding='utf-8-sig')
    html,count=re.subn(r'(<b id="panel-version">)[^<]*(</b>)',lambda m:m[1]+target+m[2],html)
    if count!=1:raise ValueError('Expected exactly one panel version')
    edits['app/panel/index.html']=html;edits['VERSION']=target+'\n'
    for name,text in edits.items():(source/name).write_text(text,encoding='utf-8',newline='\n')
    validate_versions(source,target)
    rows=[{'path':name.as_posix(),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()} for name,data in selected_files(source)]
    (source/'SOURCE_MANIFEST.json').write_text(json.dumps(rows,indent=2)+'\n',encoding='utf-8',newline='\n')
    return {'version':target,'changed':list(edits)+['SOURCE_MANIFEST.json'],'published':False}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--version',required=True)
    args=parser.parse_args();print(json.dumps(prepare(args.source,args.version)))
