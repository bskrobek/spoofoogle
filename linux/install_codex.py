"""Install a verified official Codex package; authenticate separately with codex login."""
import argparse,hashlib,io,json,platform,re,tarfile,urllib.request
from pathlib import Path

def package_asset(machine):
    architecture={'x86_64':'x86_64','amd64':'x86_64','aarch64':'aarch64','arm64':'aarch64'}.get(machine.lower())
    if architecture is None:raise ValueError('Unsupported Codex architecture: '+machine)
    return 'codex-package-'+architecture+'-unknown-linux-musl.tar.gz'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version',default='0.172.0',help='Explicit official Codex release version')
    args=parser.parse_args();version=args.version
    if not re.fullmatch(r'\d+\.\d+\.\d+',version):parser.error('Expected a numeric release version')
    asset_name=package_asset(platform.machine())
    url=f'https://api.github.com/repos/openai/codex/releases/tags/rust-v{version}'
    request=urllib.request.Request(url,headers={'User-Agent':'mini-assistant-migration'})
    with urllib.request.urlopen(request,timeout=30) as response: release=json.load(response)
    asset=next((item for item in release['assets'] if item['name']==asset_name),None)
    if asset is None:raise RuntimeError('No matching official package for this release and architecture')
    with urllib.request.urlopen(asset['browser_download_url'],timeout=90) as response: blob=response.read(300_000_001)
    if len(blob)>300_000_000: raise RuntimeError('Codex asset exceeds bound')
    digest=asset.get('digest')
    if not digest or not digest.startswith('sha256:'): raise RuntimeError('Missing release asset digest')
    if hashlib.sha256(blob).hexdigest()!=digest.split(':',1)[1]: raise RuntimeError('Release digest mismatch')
    bin_dir=Path.home()/'bin';bin_dir.mkdir(exist_ok=True)
    package=Path.home()/'.local/lib'/('mini-codex-'+version)
    package.mkdir(parents=True,exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as archive:
        members=archive.getmembers()
        if sum(m.size for m in members)>800_000_000: raise RuntimeError('Package exceeds bound')
        archive.extractall(package,filter='data')
    candidates=[p for p in package.rglob('codex') if p.is_file() and p.parent.name=='bin']
    if len(candidates)!=1: raise RuntimeError('Unexpected official package layout')
    binary=candidates[0];binary.chmod(0o755)
    link=bin_dir/'codex'
    if link.is_symlink(): link.unlink()
    elif link.exists(): raise RuntimeError('Existing codex binary requires review')
    link.symlink_to(binary)
    print(json.dumps({'installed_codex_version':version,'sha256_verified':True,'authentication':'Run codex login as the service user'}))

if __name__=='__main__':main()
