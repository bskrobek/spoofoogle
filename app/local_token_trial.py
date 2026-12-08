"""Prepare/activate/restore an owned-Mini LOCAL token experiment. No network.

Only token strings change; original durations and other protobuf fields stay.
The generated strings are not credentials valid at Google.
"""
import argparse
import json
from pathlib import Path
import secrets
import shutil

from s3_offline import fields, _vi
from owned_oauth_data import load,save,NAME

ROOT=Path(__file__).parent
TRIAL=ROOT/'local_token_trial'


def encode(entries):
    result=bytearray()
    for number,wire,value in entries:
        result.extend(_vi((number<<3)|wire))
        if wire==0:
            result.extend(_vi(value))
        elif wire==2:
            result.extend(_vi(len(value)))
            result.extend(value)
        elif wire in (1,5):
            result.extend(value)
        else:
            raise ValueError('Unsupported protobuf wire type')
    return bytes(result)


def make_local(body):
    outer=fields(body)
    result=[]
    count=0
    for number,wire,value in outer:
        if (number,wire)==(1,2):
            entries=fields(value)
            changed=[]
            tokens=[entry for entry in entries if entry[:2]==(2,2)]
            if len(tokens)!=1 or not 32<=len(tokens[0][2])<=4096:
                raise ValueError('Unexpected token response shape')
            for child,kind,item in entries:
                if (child,kind)==(2,2):
                    prefix=b'local-mini-test-'
                    item=(prefix+secrets.token_urlsafe(len(item)).encode('ascii'))[:len(item)]
                    count+=1
                changed.append((child,kind,item))
            value=encode(changed)
        result.append((number,wire,value))
    if not count:
        raise ValueError('No known token fields found')
    return encode(result),count


def prepare(root=ROOT,trial=TRIAL):
    root,trial=Path(root),Path(trial)
    original=trial/'original'
    candidate=trial/'candidate'
    original.mkdir(parents=True,exist_ok=True)
    candidate.mkdir(parents=True,exist_ok=True)
    metadata=original/(NAME+'.metadata.json')
    if not metadata.exists():
        load(root)  # Verify before retaining exact files; never display values.
        for suffix in ('.body.bin','.metadata.json'):
            shutil.copy2(root/(NAME+suffix),original/(NAME+suffix))
    response=load(original)
    if dict(response.headers).get('content-encoding','') not in ('','identity'):
        raise ValueError('Compressed source not supported by this experiment')
    body,count=make_local(response.body)
    save(candidate,body,dict(response.headers))
    report={'prepared':True,'token_strings_replaced':count,
            'other_fields_and_durations_preserved':True,'active_files_changed':False,
            'google_valid_credential':False}
    (trial/'prepared.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report


def install(source,root=ROOT):
    response=load(source)
    save(root,response.body,dict(response.headers))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('prepare','activate','restore'))
    action=parser.parse_args().action
    if action=='prepare':
        print(json.dumps(prepare()))
    else:
        install(TRIAL/('candidate' if action=='activate' else 'original'))
        print(json.dumps({'installed':action,'network_access':False}))
