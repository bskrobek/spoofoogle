"""Private bootstrap caches are scoped to one verified device identity."""
import json
from pathlib import Path
from device_onboarding import key_for

class EmulatedReplay:
    def __init__(self,root=None):
        self.baseconfig=None
        path=Path(root)/'public_baseconfig.body.bin' if root is not None else None
        if path is not None and path.is_file():
            from public_baseconfig import load
            self.baseconfig=load(path)
    def match_response(self,host,path,body):
        from urllib.parse import urlsplit
        if self.baseconfig is not None and host=='clients3.google.com' and urlsplit(path).path=='/cast/chromecast/device/baseconfig' and not body:
            from bootstrap_replay import Response
            return Response(status=200,headers=[('content-type','application/json')],body=self.baseconfig,route_id='local_public_baseconfig',request_method='GET')
        return None

def directory_for(profile,root):
    root=Path(root);base=(root.parent/'runtime/device_bootstrap').resolve()
    directory=base/key_for(profile['id'])
    if not directory.exists():return None
    if directory.is_symlink() or not directory.resolve().is_relative_to(base):raise ValueError('Unsafe bootstrap profile')
    identity=json.loads((directory/'identity.json').read_text())
    if any(identity.get(k)!=profile.get(k) for k in ('id','mac','model')):raise ValueError('Bootstrap identity differs from speaker')
    return directory

class OwnedReplay:
    def __init__(self,directory,replay):
        self.directory=directory;self.replay=replay
        # A partial, device-owned cache is valid without unrelated replay files,
        # but every present configuration must still pass its integrity checks.
        if (directory/'device_baseconfig.metadata.json').is_file():
            from live_baseconfig_data import load
            load(directory)
        if (directory/'public_baseconfig.metadata.json').is_file():
            from public_baseconfig import load
            load(directory/'public_baseconfig.body.bin')
    def match_response(self,host,path,body):
        from urllib.parse import urlsplit
        if host=='clients3.google.com' and urlsplit(path).path=='/cast/chromecast/device/baseconfig' and not body:
            if (self.directory/'device_baseconfig.metadata.json').is_file():
                from live_baseconfig_data import load
                return load(self.directory)
            if (self.directory/'public_baseconfig.metadata.json').is_file():
                from public_baseconfig import load
                from bootstrap_replay import Response
                return Response(status=200,headers=[('content-type','application/json')],body=load(self.directory/'public_baseconfig.body.bin'),route_id='local_public_baseconfig',request_method='GET')
        if host=='clients3.google.com' and urlsplit(path).path=='/cast/orchestration/googleoauthtoken' and (self.directory/'owned_oauth.metadata.json').exists():
            from owned_oauth_data import load
            return load(self.directory)
        return self.replay.match_response(host,path,body)

def capture_client(profile,root):
    directory=directory_for(profile,root)
    if directory is None:return None
    from registration_capture_client import RegistrationCapture
    return RegistrationCapture(directory)

def load(profile,root):
    directory=directory_for(profile,root)
    if directory is None:return EmulatedReplay(root)
    if not (directory/'bootstrap_replies/manifest.json').exists():
        owned=any((directory/name).is_file() for name in ('device_baseconfig.metadata.json','public_baseconfig.metadata.json'))
        return OwnedReplay(directory,EmulatedReplay(None if owned else root))
    from bootstrap_replay import BootstrapReplay
    replay=BootstrapReplay(directory/'bootstrap_replies',baseconfig_path=directory/'public_baseconfig.body.bin' if (directory/'public_baseconfig.body.bin').exists() else None,registration_directory=directory if (directory/'registration_response.metadata.json').exists() else None,device_baseconfig_directory=directory if (directory/'device_baseconfig.metadata.json').exists() else None,cast_assets_directory=directory/'cast_receiver_cache' if (directory/'cast_receiver_cache/manifest.json').exists() else None)

    return OwnedReplay(directory,replay)
