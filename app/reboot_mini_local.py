"""One ordinary LAN reboot, guarded by ready isolated local configuration.

No reset, account changes, Google connection or retry loop exists here.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import urllib.request
from urllib.error import HTTPError

from public_baseconfig import load
from cached_s3_nat import server_alive

ROOT = Path(__file__).resolve().parent


def main():
    state = json.loads((ROOT / 'probe_state.json').read_text(encoding='utf-8-sig'))
    ready = json.loads((ROOT / 'offline_ready.json').read_text(encoding='utf-8-sig'))
    if (state.get('status') != 'running' or not state.get('mini_ipv4_wan_blocked')
            or state.get('baseline_fallback') or state.get('pc_google_upstream')
            or not ready.get('public_baseconfig_enabled')
            or ready.get('pid') != state.get('server_pid')
            or not server_alive(state['server_pid'])):
        raise RuntimeError('Isolated local bootstrap server is not ready; no reboot sent')
    load(ROOT / 'public_baseconfig.body.bin')
    proof = {'requested_at': datetime.now(timezone.utc).isoformat(),
             'ordinary_reboot': True, 'factory_reset': False,
             'server_pid': state['server_pid'], 'http_status': None,
             'error_type': None}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    from network_environment import load as load_network
    target=load_network(ROOT,require_legacy=True)['mini_ip']
    request = urllib.request.Request('http://'+target+':8008/setup/reboot',
        data=b'{"params":"now"}', headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with opener.open(request, timeout=5) as response:
            proof['http_status'] = response.status
            response.read(1024)  # Never log device response body.
    except HTTPError as error:
        proof['http_status'] = error.code
        proof['error_type'] = type(error).__name__
    except Exception as error:
        proof['error_type'] = type(error).__name__
    (ROOT / 'ordinary_reboot_result.json').write_text(json.dumps(proof, indent=2), encoding='utf-8')
    print(json.dumps(proof))


if __name__ == '__main__':
    main()
