"""Build update assets from allowlisted public source, never from installation data."""
import argparse,hashlib,json,shutil,sys
from pathlib import Path
from build_source import build
from prepare_release import validate_versions
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from release_updates import version,version_key,validate_tree,PROTOCOL,DATA_SCHEMA

def release(source,output,target):
    source=Path(source);output=Path(output)
    version_key(target)
    validate_versions(source,target)
    if output.exists():raise ValueError('Choose a new release output directory')
    output.mkdir(parents=True)
    name='spoofoogle-'+target
    result=build(source,output/name)
    validate_tree(output/name)
    metadata={'version':target,'updater_protocol':PROTOCOL,'data_schema':DATA_SCHEMA,'migrations':[],'service_schema':1,'python_min':[3,12]}
    (output/'release.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8')
    assets=[output/(name+'.tar.gz'),output/'release.json']
    (output/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in assets),encoding='ascii')
    return {'assets':[p.name for p in assets]+['SHA256SUMS'],'source':result['directory']}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--version',required=True)
    args=parser.parse_args();print(json.dumps(release(args.source,args.output,args.version.removeprefix('v'))))
