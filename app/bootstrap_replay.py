"""Verified local bootstrap fixture lookup; no HTTP/TLS/socket or outbound code."""
from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from extract_bootstrap_replies import TARGETS, Response as CapturedResponse, validate_body, request_profile

ROOT = Path(__file__).resolve().parent


@dataclass
class Response:
    status: int
    headers: list[tuple[str, str]]
    body: bytes = field(repr=False)
    trailers: list[tuple[str, str]] = field(default_factory=list)
    route_id: str = ''
    request_method: str = 'POST'


class BootstrapReplay:
    """Read and verify all fixtures once. Corrupt/incomplete fixtures fail closed."""
    def __init__(self, directory=ROOT / 'bootstrap_replies', baseconfig_path=None,registration_directory=None,device_baseconfig_directory=None,cast_assets_directory=None):
        self._cast_assets=None
        if cast_assets_directory is not None:
            from cast_receiver_assets import CastAssets
            self._cast_assets=CastAssets(cast_assets_directory)
        self._device_baseconfig=None
        if device_baseconfig_directory is not None:
            from live_baseconfig_data import load
            self._device_baseconfig=load(device_baseconfig_directory)
        self._registration=None
        self._oauth=None
        if registration_directory is not None:
            from registration_capture_data import load_response
            self._registration=load_response(registration_directory)
            if (Path(registration_directory)/'owned_oauth.metadata.json').is_file():
                from owned_oauth_data import load
                self._oauth=load(registration_directory)
        self._baseconfig = None
        if baseconfig_path is not None:
            from public_baseconfig import load
            self._baseconfig = load(baseconfig_path)
        self.directory = Path(directory).resolve()
        manifest = json.loads((self.directory / 'manifest.json').read_text(encoding='utf-8'))
        self._routes = {}
        for entry in manifest['fixtures']:
            key = entry['host'], entry['path']
            if key not in TARGETS:
                raise ValueError('Manifest contains an unknown bootstrap endpoint')
            if entry['completeness'] != 'complete' or entry['http_status'] != '200' or not entry['successful']:
                raise ValueError('Refusing incomplete or unsuccessful bootstrap fixture')
            filename = entry['body_file']
            if not re.fullmatch(r'[A-Za-z0-9_-]+\.body\.bin', filename):
                raise ValueError('Invalid bootstrap fixture basename')
            path = self.directory / filename
            if path.resolve().parent != self.directory:
                raise ValueError('Bootstrap fixture escapes its directory')
            body = path.read_bytes()
            if len(body) != entry['length'] or hashlib.sha256(body).hexdigest() != entry['sha256']:
                raise ValueError('Bootstrap fixture length or SHA256 mismatch')
            content_type = entry['content_type']
            encoding = entry['content_encoding']
            if any(char in content_type + encoding for char in '\r\n'):
                raise ValueError('Unsafe response metadata')
            grpc = content_type.lower().startswith('application/grpc')
            if grpc and entry['grpc_status'] != '0':
                raise ValueError('Refusing captured gRPC failure')
            if grpc and entry.get('grpc_encoding'):
                raise ValueError('Compressed per-message gRPC replay is not supported')
            validate_body(body, CapturedResponse(content_type=content_type,
                content_encoding=encoding, grpc_encoding=entry.get('grpc_encoding', '')))
            headers = [('content-type', content_type), ('content-length', str(len(body)))]
            if encoding:
                headers.append(('content-encoding', encoding))
            response = Response(status=200, headers=headers, body=body,
                trailers=[('grpc-status', '0')] if grpc else [],
                route_id=entry['route_id'], request_method=entry['method'])
            profiles = frozenset(entry.get('request_profile_sha256s', []))
            if key[1].endswith('/Get') and (not profiles or any(
                    not re.fullmatch(r'[0-9a-f]{64}', profile) for profile in profiles)):
                raise ValueError('Lycra Get fixture lacks an unambiguous routing profile')
            existing = self._routes.setdefault(key, [])
            if key[1].endswith('/Get'):
                if any(profiles & other_profiles for other_profiles, other_response in existing):
                    raise ValueError('Ambiguous Lycra Get profiles')
            elif existing:
                raise ValueError('Duplicate bootstrap endpoint')
            existing.append((profiles, response))

    def match_response(self, host, path, request_body):
        host = host.lower().rstrip('.')
        if host.endswith(':443'):
            host = host[:-4]
        try:
            key = host, urlsplit(path).path
        except ValueError:
            return None
        if self._cast_assets is not None and host=='www.gstatic.com' and not request_body:
            asset=self._cast_assets.match(path)
            if asset is not None:
                body,kind=asset
                return Response(status=200,headers=[('content-type',kind),('content-length',str(len(body)))],
                    body=body,route_id='local_cast_asset',request_method='GET')
        if self._registration is not None and key==('clients3.google.com','/cast/cloudcast/device/register'):
            response=self._registration
            return Response(status=response.status,headers=list(response.headers),body=response.body,
                trailers=[],route_id=response.route_id,request_method='POST')
        if self._oauth is not None and key==('clients3.google.com','/cast/orchestration/googleoauthtoken'):
            response=self._oauth
            return Response(status=200,headers=list(response.headers),body=response.body,
                trailers=[],route_id=response.route_id,request_method='POST')
        if self._device_baseconfig is not None and key==('clients3.google.com','/cast/chromecast/device/baseconfig') and not request_body:
            response=self._device_baseconfig
            return Response(status=200,headers=list(response.headers),body=response.body,
                trailers=[],route_id=response.route_id,request_method='GET')
        if (self._baseconfig is not None and key == ('clients3.google.com',
                '/cast/chromecast/device/baseconfig') and not request_body):
            return Response(status=200, headers=[('content-type', 'application/json'),
                            ('content-length', str(len(self._baseconfig)))],
                            body=self._baseconfig, route_id='local_public_baseconfig',
                            request_method='GET')
        routes = self._routes.get(key)
        if not routes:
            return None
        if key[1].endswith('/Get'):
            try:
                profile = request_profile(bytes(request_body))
            except (ValueError, TypeError):
                return None
            matched = [response for profiles, response in routes if profile in profiles]
            if len(matched) != 1:
                return None
            response = matched[0]
        else:
            response = routes[0][1]
        # Return independent mutable header/trailer lists. Opaque immutable body
        # bytes remain cached and are excluded from dataclass repr/log output.
        return Response(status=response.status, headers=list(response.headers), body=response.body,
                        trailers=list(response.trailers), route_id=response.route_id,
                        request_method=response.request_method)


@lru_cache(maxsize=1)
def _default_replay():
    return BootstrapReplay()


def match_response(host, path, request_body):
    return _default_replay().match_response(host, path, request_body)
