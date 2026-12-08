"""Read the owner's historical S3 protocol key; never display it or use upstream."""
import argparse
import hashlib
import json
from pathlib import Path

import public_baseconfig as config

ROOT=Path(__file__).resolve().parent
RPC='/speech.s3.S3StubbyClientConnectorService/S3Bidi'


def header_key(headers):
    headers=list(headers.items()) if isinstance(headers,dict) else list(headers)
    if dict(headers).get(':path')!=RPC:
        return None
    values=[value for name,value in headers if name.lower()=='x-goog-api-key']
    if not values:
        return None
    if len(values)!=1 or not isinstance(values[0],str) or not 32<=len(values[0])<=256:
        raise ValueError('Unexpected historical S3 key metadata')
    return values[0]


def collect(source):
    from extract_bootstrap_replies import frames, header_limit, unpad
    from hpack import Decoder
    keys=set()
    requests=0
    for request in Path(source).glob('fwd_*_mini2google.bin'):
        response=request.with_name(request.name.replace('_mini2google.bin','_google2mini.bin'))
        if not response.is_file():
            continue
        decoder=Decoder(max_header_list_size=262144)
        decoder.max_allowed_table_size=header_limit(frames(response))
        pending=bytearray()
        stream=None
        for frame in frames(request):
            if frame.kind==1:
                if stream is not None:
                    raise ValueError('Interrupted owned HPACK block')
                stream=frame.stream
                payload=unpad(frame.payload,frame.flags)
                pending=bytearray(payload[5:] if frame.flags&32 else payload)
            elif frame.kind==9:
                if stream!=frame.stream:
                    raise ValueError('Mismatched owned HPACK continuation')
                pending.extend(frame.payload)
            else:
                if stream is not None:
                    raise ValueError('Interrupted owned HPACK continuation')
                continue
            if not frame.flags&4:
                continue
            # Only this explicitly owned-key reader sees the full decoded list.
            # The shared capture metadata reader continues excluding credentials.
            headers=decoder.decode(bytes(pending))
            pending.clear()
            stream=None
            if dict(headers).get(':path')==RPC:
                requests+=1
            value=header_key(headers)
            if value is not None:
                keys.add(value)
    return keys,requests


def prepare(public_body,key):
    original=config.validate(public_body)
    if not original['remote_control_config_present']:
        raise ValueError('Incomplete public bootstrap configuration')
    document=json.loads(public_body[4:])
    document['s3_api_key']=key
    return b")]}'\n"+json.dumps(document,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True,help='Directory containing your own saved capture')
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args()
    keys,requests=collect(args.source)
    report={'historical_s3_requests':requests,'unique_protocol_keys':len(keys),
            'key_value_printed':False,'network_used':False,'installed':False}
    if args.install:
        if len(keys)!=1:
            raise ValueError('Historical S3 key is absent or ambiguous; no configuration changed')
        original=config.read_bounded(ROOT/'public_baseconfig.review.bin')
        derived=prepare(original,next(iter(keys)))
        installed=config._install_body(derived,ROOT/'public_baseconfig.body.bin',{
            'source_sha256':hashlib.sha256(original).hexdigest(),
            'local_overrides':['s3_api_key'],
            's3_key_origin':'owned historical Mini x-goog-api-key header',
            'google_upstream_required':False})
        report.update({'installed':True,'derived_sha256':installed['sha256'],
                       'device_acceptance_verified':False})
    print(json.dumps(report))
