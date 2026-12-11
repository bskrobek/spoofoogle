"""Resolve an existing release tag only when its commit belongs to main."""
import argparse,re,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from release_updates import version_key

def resolve(root,tag,workflow_ref):
    if workflow_ref!='refs/heads/main':raise ValueError('Run the release workflow from main')
    if not isinstance(tag,str) or not tag.startswith('v'):raise ValueError('Use an existing v-prefixed version tag')
    version_key(tag)
    def git(*args):
        return subprocess.run(['git',*args],cwd=root,text=True,capture_output=True,check=True).stdout.strip()
    try:
        commit=git('rev-parse','--verify','refs/tags/'+tag+'^{commit}')
        if not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('Invalid release commit')
        git('merge-base','--is-ancestor',commit,'refs/remotes/origin/main')
    except subprocess.CalledProcessError:
        raise ValueError('Release tag must exist and its commit must be in origin/main history') from None
    return commit

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag',required=True);parser.add_argument('--workflow-ref',required=True)
    args=parser.parse_args()
    print('commit='+resolve(Path.cwd(),args.tag,args.workflow_ref))
