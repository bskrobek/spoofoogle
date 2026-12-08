"""Synthetic bootstrap fixtures: no recordings, account IDs or installation data."""
import gzip,hashlib,json
from pathlib import Path
from bootstrap_replay import request_profile
from s3_offline import _grpc,_vi

def empty_routes(root):
    directory=Path(root)/'synthetic-bootstrap-replies'
    directory.mkdir(exist_ok=True)
    (directory/'manifest.json').write_text(json.dumps({'fixtures':[]}))
    return directory

def bootstrap_tree(root):
    root=Path(root);output=root/'bootstrap_replies';output.mkdir()
    shapes=root/'assets/test_request_shapes';shapes.mkdir(parents=True)
    get_path='/nest.cloud.platform.lycra.LycraService/Get'
    fixtures=[];candidates=[];index={}
    def add(route,host,path,raw,kind='application/grpc',encoding=''):
        filename=route+'.body.bin';(output/filename).write_bytes(raw)
        entry={'route_id':route,'host':host,'path':path,'method':'POST','body_file':filename,
               'length':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'completeness':'complete',
               'http_status':'200','successful':True,'grpc_status':'0' if kind.startswith('application/grpc') else '',
               'content_type':kind,'content_encoding':encoding,'grpc_encoding':''}
        fixtures.append(entry);return entry
    first=add('lycra_get_wide','lycraservice-pa.googleapis.com',get_path,_grpc(b'\x08\x01\x12\x04data'))
    second=add('lycra_get_small','lycraservice-pa.googleapis.com',get_path,_grpc(b'\x08\x02'))
    for i in range(27):
        group=i%2;request=_grpc(_vi((group+1)<<3)+_vi(i+1));stream=i*2+1
        filename='synthetic-request-'+str(i)+'.bin';(shapes/filename).write_bytes(request)
        index['synthetic-get#'+str(stream)]=filename
        entry=(first,second)[group]
        if 'request_profile_sha256s' not in entry:
            entry.update(request_profile_sha256s=[request_profile(request)],request_source_file='synthetic-get',stream=stream)
        candidates.append({**entry,'request_source_file':'synthetic-get','stream':stream})
    add('lycra_update','lycraservice-pa.googleapis.com','/nest.cloud.platform.lycra.LycraService/Update',_grpc(b'\x08\x01'))
    add('lycra_report_response','lycraservice-pa.googleapis.com','/nest.cloud.platform.lycra.LycraService/ReportResponse',_grpc(b''))
    add('experiments_and_configs','www.googleapis.com','/experimentsandconfigs/v1/getExperimentsAndConfigs',b'{"synthetic":true}','application/json')
    add('play_log','play.googleapis.com','/log',gzip.compress(b'{"nextRequestWaitMillis":"86400000"}',mtime=0),'application/json','gzip')
    (shapes/'index.json').write_text(json.dumps(index))
    manifest={'fixtures':fixtures,'candidates':candidates,'get_routing':{'unique_in_captures':True,'ambiguous_profiles':[]},'provenance':'synthetic test data'}
    (output/'manifest.json').write_text(json.dumps(manifest))
    return output
