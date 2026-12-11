"""Publish verified updater assets through an ID-addressed draft; never retag or replace public releases."""
import argparse,hashlib,json,re,subprocess,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from release_updates import version_key

def gh(*args,output=None):
    result=subprocess.run(['gh',*args],stdout=output if output is not None else subprocess.PIPE,stderr=subprocess.PIPE,text=output is None)
    if result.returncode:
        text=result.stderr if isinstance(result.stderr,str) else (result.stderr or b'').decode('utf-8',errors='replace')
        status=re.search(r'HTTP\s+(\d{3})',text)
        operation=' '.join(args[:2]) if args and args[0]=='release' else 'api'
        raise RuntimeError('GitHub CLI '+operation+' failed'+(' (HTTP '+status[1]+')' if status else ''))
    return result.stdout

def api(path,*args):return json.loads(gh('api',path,*args))

def verify_tag(prefix,tag,commit):
    reference=api(prefix+'/git/ref/tags/'+tag)['object']
    for _ in range(5):
        if reference.get('type')=='commit':break
        if reference.get('type')!='tag':raise ValueError('Unsupported tag target')
        reference=api(prefix+'/git/tags/'+reference['sha'])['object']
    if reference.get('type')!='commit' or reference.get('sha')!=commit:raise ValueError('Tag moved or commit mismatch')

def draft(value,tag,names,complete=False):
    if value.get('draft') is not True:raise ValueError('Refusing to overwrite an already public release')
    if type(value.get('id')) is not int or value['id']<=0 or value.get('tag_name')!=tag:raise ValueError('Draft identity mismatch')
    assets=value.get('assets',[])
    if not isinstance(assets,list) or any(not isinstance(item,dict) for item in assets):raise ValueError('Invalid draft assets')
    listed=[item.get('name') for item in assets]
    if len(set(listed))!=len(listed) or set(listed)-set(names) or complete and set(listed)!=set(names):raise ValueError('Draft contains unexpected assets')
    return value['id']

def asset_signature(assets,folder):
    signature=set();ids=set()
    for item in assets:
        asset_id=item.get('id');name=item['name']
        if type(asset_id) is not int or asset_id<=0 or asset_id in ids or item.get('state')!='uploaded' or item.get('size')!=(folder/name).stat().st_size:raise ValueError('Invalid uploaded asset metadata')
        ids.add(asset_id);signature.add((asset_id,name,item['size'],item['state']))
    return signature

def publish(repository,tag,commit,assets):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repository):raise ValueError('Invalid repository')
    if not tag.startswith('v') or not re.fullmatch(r'[0-9a-f]{40}',commit):raise ValueError('Expected vVERSION and full commit SHA')
    target=tag[1:];version_key(target);assets=Path(assets)
    names=['spoofoogle-'+target+'.tar.gz','release.json','SHA256SUMS']
    metadata=json.loads((assets/'release.json').read_text())
    if metadata.get('version')!=target:raise ValueError('Release metadata version mismatch')
    checks={}
    for line in (assets/'SHA256SUMS').read_text().splitlines():
        checksum,name=line.split('  ',1)
        if name in checks or not re.fullmatch('[a-f0-9]{64}',checksum):raise ValueError('Invalid checksums')
        checks[name]=checksum
    if set(checks)!=set(names[:2]):raise ValueError('Unexpected checksum assets')
    for name in names[:2]:
        if hashlib.sha256((assets/name).read_bytes()).hexdigest()!=checks[name]:raise ValueError('Local checksum mismatch')
    prefix='repos/'+repository
    verify_tag(prefix,tag,commit)
    pages=json.loads(gh('api','--paginate','--slurp',prefix+'/releases?per_page=100'))
    existing=next((item for page in pages for item in page if item['tag_name']==tag),None)
    prerelease='-' in target
    if existing is None:
        existing=api(prefix+'/releases','--method','POST','-f','tag_name='+tag,'-f','target_commitish='+commit,'-f','name='+tag,'-F','draft=true','-F','prerelease='+str(prerelease).lower(),'-F','generate_release_notes=true')
    release_id=draft(existing,tag,names);resource=prefix+'/releases/'+str(release_id)
    draft(api(resource),tag,names)
    gh('release','upload',tag,*[str(assets/name) for name in names],'--repo',repository,'--clobber')
    release=api(resource)
    if draft(release,tag,names,complete=True)!=release_id:raise ValueError('Draft identity changed')
    signature=asset_signature(release['assets'],assets)
    # Drafts are not retrieved/downloaded through the published-release tag endpoint.
    with tempfile.TemporaryDirectory(prefix='spoofoogle-release-verify-') as temporary:
        for item in release['assets']:
            path=Path(temporary)/item['name']
            with path.open('wb') as output:
                gh('api',prefix+'/releases/assets/'+str(item['id']),'-H','Accept: application/octet-stream',output=output)
            if hashlib.sha256(path.read_bytes()).digest()!=hashlib.sha256((assets/item['name']).read_bytes()).digest():raise ValueError('Uploaded asset mismatch')
    verify_tag(prefix,tag,commit)
    latest=api(resource)
    if draft(latest,tag,names,complete=True)!=release_id or asset_signature(latest['assets'],assets)!=signature:raise ValueError('Draft assets changed during verification')
    published=api(resource,'--method','PATCH','-F','draft=false','-F','prerelease='+str(prerelease).lower(),'-f','make_latest='+str(not prerelease).lower())
    if published.get('id')!=release_id or published.get('tag_name')!=tag or published.get('draft') is not False or published.get('prerelease') is not prerelease:raise ValueError('Publication result mismatch')
    return {'tag':tag,'commit':commit,'assets':names,'published':True,'release_id':release_id}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository',required=True);parser.add_argument('--tag',required=True);parser.add_argument('--commit',required=True);parser.add_argument('--assets',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(publish(args.repository,args.tag,args.commit,args.assets)))
