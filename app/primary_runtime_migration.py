"""Reversible migration of a former standalone speaker to the shared manager."""
import hashlib,json,os,shutil,socket,sqlite3,tempfile,time
from pathlib import Path
from panel_data import read_json,atomic_json
from device_onboarding import key_for,profile_path
from device_resources import allocate
from speaker_ha_binding import select_device
from speaker_transport_profiles import for_model
from network_environment import normalize
from ha_local_assist import unpack

HISTORY=('native_turns.jsonl','transcript_diagnostics.jsonl','local_ha_turns.jsonl','codex_turns.jsonl','stt_diagnostic_turns.jsonl')

def owned(path,root,recursive=False):
    path=Path(path);owner=Path(root).parent.stat()
    if not path.resolve().is_relative_to(Path(root).parent.resolve()):raise ValueError('Path outside project')
    paths=[path]
    if recursive and path.is_dir():paths+=list(path.rglob('*'))
    for item in paths:
        if item.exists() and not item.is_symlink():
            if os.geteuid()==0:os.chown(item,owner.st_uid,owner.st_gid)

def write(path,value,root):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    atomic_json(path,value);owned(path,root);owned(path.parent,root)

def _proof(root):
    path=root.parent/'logs/native_turns.jsonl'
    if not path.is_file():raise ValueError('No verified native response history')
    latest=None
    for line in path.read_text(encoding='utf-8').splitlines():
        try:row=json.loads(line)
        except ValueError:continue
        if row.get('transport')=='native_s3' and row.get('delivery')=='submitted' and row.get('terminal_submitted'):latest=row
    if latest is None:raise ValueError('No verified native response history')
    return latest

def owner_mcp_config(root):
    import pwd
    owner=pwd.getpwuid(Path(root).resolve().parent.stat().st_uid)
    return Path(owner.pw_dir)/'.codex/config.toml'

def prepare(root,client=None):
    root=Path(root).resolve();project=root.parent
    network=read_json(root/'linux_network.json',{});deployment=read_json(root/'deployment.json',{})
    if deployment.get('legacy_primary') is False or not network.get('mini_ip'):raise ValueError('No standalone speaker remains to migrate')
    primary=read_json(project/'runtime/speaker_primary.json',{}).get('voice_device') or read_json(root/'voice_device.json',{})
    if primary.get('ip_address')!=network['mini_ip'] or not primary.get('cast_entity_id'):raise ValueError('Standalone identity is incomplete')
    from ha_entity_catalog import Client
    client=client or Client(timeout=4,config_path=owner_mcp_config(root))
    detail=unpack(client.rpc('tools/call',{'name':'ha_get_device','arguments':{'entity_id':primary['cast_entity_id']}})).get('device',{})
    identifiers=[value for name,value in detail.get('identifiers',[]) if name=='cast']
    if len(identifiers)!=1:raise ValueError('Ambiguous Cast identity')
    device,entity,area=select_device([detail],identifiers[0])
    transport=for_model(device.get('model'))
    ident=identifiers[0];key=key_for(ident)
    if profile_path(root,key).exists():raise ValueError('Managed profile already exists; resolve it before migration')
    proof=_proof(root)
    if (root/'bootstrap_replies/manifest.json').exists():
        from bootstrap_replay import BootstrapReplay
        BootstrapReplay(root/'bootstrap_replies',baseconfig_path=root/'public_baseconfig.body.bin' if (root/'public_baseconfig.body.bin').exists() else None,registration_directory=root if (root/'registration_response.metadata.json').exists() else None,device_baseconfig_directory=root if (root/'device_baseconfig.metadata.json').exists() else None,cast_assets_directory=root/'cast_receiver_cache' if (root/'cast_receiver_cache/manifest.json').exists() else None)
    if (project/'runtime/device_bootstrap'/key).exists():raise ValueError('Destination bootstrap profile already exists')
    timer=project/'runtime/device_agents'/key/'runtime/timers.sqlite3'
    if timer.exists():raise ValueError('Destination timer database already exists')
    profile={'id':ident,'key':key,'ip':network['mini_ip'],'mac':network['mini_mac'],'name':primary.get('name') or device.get('name') or transport.model,'model':transport.model,'room':primary.get('room') or area.replace('_',' '),'profile':'native-s3','state':'checked','checked_at':time.time(),'desired_mode':'agent' if deployment.get('legacy_primary_enabled',True) is not False else None,'agent_available':True,'transport_verified':True}
    binding={'expected_mac':profile['mac'],'room':profile['room'],'ha_area_id':area,'ha_device_id':device['id'],'cast_entity_id':entity}
    for field in ('music_assistant_entity_id','music_assistant_config_entry_id'):
        if primary.get(field):binding[field]=primary[field]
    folder=project/'runtime/migrations'/('shared-runtime-'+str(time.time_ns()));folder.mkdir(parents=True,mode=0o700)
    owned(folder.parent,root);owned(folder,root)
    tracked=['app/linux_network.json','app/deployment.json','app/device_agent_bindings.json','runtime/device_resources.json','runtime/speaker_id_aliases.json',f'runtime/device_profiles/{key}.json',f'runtime/device_evidence/{key}.json',f'runtime/speaker_preferences/{key}.json','runtime/speaker_preferences/primary.json','runtime/speaker_primary.json','app/panel/app.js']
    snapshots=[]
    for index,name in enumerate(tracked):
        path=project/name
        if not path.resolve().is_relative_to(project):raise ValueError('Unsafe migration source')
        exists=path.is_file();data=path.read_bytes() if exists else b''
        backup=folder/(str(index)+'.bin')
        if exists:backup.write_bytes(data);backup.chmod(0o600);owned(backup,root)
        snapshots.append({'path':name,'exists':exists,'sha':hashlib.sha256(data).hexdigest(),'backup':backup.name})
    plan={'schema':1,'root':str(root),'folder':str(folder),'created':time.time(),'key':key,'profile':profile,'binding':binding,'proof_at':proof.get('recorded_utc_seconds',proof.get('started',0)),'files':snapshots,'old_worker_keys':read_json(project/'runtime/device_manager.json',{}).get('active_keys',[])}
    write(folder/'plan.json',plan,root)
    return plan

def commit(plan):
    root=Path(plan['root']);project=root.parent;folder=Path(plan['folder']);key=plan['key'];profile=plan['profile']
    for item in plan['files']:
        path=project/item['path'];data=path.read_bytes() if path.exists() else b''
        if path.is_file()!=item['exists'] or hashlib.sha256(data).hexdigest()!=item['sha']:raise ValueError('Configuration changed after preparation')
    write(folder/'status.json',{'state':'applying'},root)
    network=read_json(root/'linux_network.json',{})
    network.pop('mini_ip',None);network.pop('mini_mac',None)
    write(root/'linux_network.json',normalize(network),root)
    deployment=read_json(root/'deployment.json',{});deployment.update(legacy_primary=False,legacy_primary_enabled=False)
    write(root/'deployment.json',deployment,root)
    bindings=read_json(root/'device_agent_bindings.json',{});bindings[profile['id']]=plan['binding'];write(root/'device_agent_bindings.json',bindings,root)
    previous=project/'runtime/speaker_preferences/primary.json'
    if previous.is_file():write(project/f'runtime/speaker_preferences/{key}.json',read_json(previous,{}),root)
    profile={**profile,**allocate(profile,root)}
    write(profile_path(root,key),profile,root)
    write(project/f'runtime/device_evidence/{key}.json',{'id':profile['id'],'mac':profile['mac'],'ip':profile['ip'],'verified_at':plan['proof_at'],'s3_tls_accepted':1,'response_submitted':1,'source':'migrated_native_s3_profile'},root)
    from speaker_settings import config_root
    config_root(root,key,profile=profile)
    owned(project/f'runtime/speaker_configs/{key}',root,True)
    destination=project/f'runtime/device_agents/{key}'
    (destination/'runtime').mkdir(parents=True,exist_ok=True)
    if (root/'bootstrap_replies/manifest.json').exists():
        bootstrap=project/'runtime/device_bootstrap'/key
        bootstrap.mkdir(parents=True,mode=0o700,exist_ok=False)
        for name in ('bootstrap_replies','cast_receiver_cache'):
            source=root/name
            if source.is_dir():shutil.copytree(source,bootstrap/name)
        for name in ('registration_response.body.bin','registration_response.metadata.json','owned_oauth.body.bin','owned_oauth.metadata.json','device_baseconfig.body.bin','device_baseconfig.metadata.json','public_baseconfig.body.bin','public_baseconfig.metadata.json'):
            source=root/name
            if source.is_file():shutil.copy2(source,bootstrap/name)
        write(bootstrap/'identity.json',{k:profile[k] for k in ('id','mac','model')},root)
        owned(bootstrap,root,True)
        owned(bootstrap.parent,root)
    source=project/'runtime/timers.sqlite3'
    if source.is_file():
        with sqlite3.connect(source) as source_db,sqlite3.connect(destination/'runtime/timers.sqlite3') as target_db:source_db.backup(target_db)
    (destination/'logs').mkdir(exist_ok=True)
    for name in HISTORY:
        source=project/'logs'/name
        if source.is_file():shutil.copy2(source,destination/'logs'/name)
    owned(destination,root,True)
    owned(project/'runtime/device_resources.json',root)
    aliases=read_json(project/'runtime/speaker_id_aliases.json',{});aliases['primary']=key;write(project/'runtime/speaker_id_aliases.json',aliases,root)
    write(folder/'status.json',{'state':'committed','key':key},root)
    return key

def rollback(plan):
    root=Path(plan['root']);project=root.parent;folder=Path(plan['folder'])
    for item in reversed(plan['files']):
        path=project/item['path']
        if not path.resolve().is_relative_to(project):raise ValueError('Unsafe rollback target')
        if item['exists']:
            path.parent.mkdir(parents=True,exist_ok=True);target=path.resolve();target.write_bytes((folder/item['backup']).read_bytes());owned(target,root)
        elif path.exists():path.unlink()
    for source,name in ((project/'runtime/device_bootstrap'/plan['key'],'rolled_back_bootstrap'),(project/'runtime/device_agents'/plan['key'],'rolled_back_agent')):
        if source.exists():
            if not source.resolve().is_relative_to(project):raise ValueError('Unsafe rollback archive')
            source.rename(folder/name)
    write(folder/'status.json',{'state':'rolled_back'},root)
