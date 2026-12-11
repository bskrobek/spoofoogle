"""Publish verified updater assets through a draft release; never replace a public release."""
import argparse,hashlib,json,re,subprocess,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from release_updates import version_key

def gh(*args):
    return subprocess.run(['gh',*args],check=True,capture_output=True,text=True).stdout

def api(path):
    return json.loads(gh('api',path))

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
    reference=api(prefix+'/git/ref/tags/'+tag)['object']
    for _ in range(5):
        if reference['type']=='commit':break
        if reference['type']!='tag':raise ValueError('Unsupported tag target')
        reference=api(prefix+'/git/tags/'+reference['sha'])['object']
    if reference.get('type')!='commit' or reference['sha']!=commit:raise ValueError('Tag moved or commit mismatch')
    pages=json.loads(gh('api','--paginate','--slurp',prefix+'/releases?per_page=100'))
    existing=next((item for page in pages for item in page if item['tag_name']==tag),None)
    if existing and not existing['draft']:raise ValueError('Refusing to overwrite an already public release')
    prerelease='-' in target
    if not existing:
        args=['release','create',tag,'--repo',repository,'--verify-tag','--draft','--title',tag,'--generate-notes']
        if prerelease:args.append('--prerelease')
        gh(*args)
    gh('release','upload',tag,*[str(assets/name) for name in names],'--repo',repository,'--clobber')
    release=api(prefix+'/releases/tags/'+tag)
    if not release['draft'] or set(a['name'] for a in release['assets'])!=set(names):raise ValueError('Draft contains unexpected assets')
    # Read uploaded bytes back while the release is still private.
    with tempfile.TemporaryDirectory(prefix='spoofoogle-release-verify-') as temporary:
        gh('release','download',tag,'--repo',repository,'--dir',temporary)
        for name in names:
            if hashlib.sha256((Path(temporary)/name).read_bytes()).digest()!=hashlib.sha256((assets/name).read_bytes()).digest():raise ValueError('Uploaded asset mismatch')
    gh('release','edit',tag,'--repo',repository,'--draft=false','--prerelease='+str(prerelease).lower(),'--latest='+str(not prerelease).lower())
    return {'tag':tag,'commit':commit,'assets':names,'published':True}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository',required=True);parser.add_argument('--tag',required=True);parser.add_argument('--commit',required=True);parser.add_argument('--assets',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(publish(args.repository,args.tag,args.commit,args.assets)))
