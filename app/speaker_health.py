"""Read-only readiness and TLS rejection diagnostics, separate from process state."""
from datetime import datetime
from pathlib import Path
import re,threading,time
from panel_data import read_json,tail_lines
from speaker_transport_profiles import BOOTSTRAP_HOSTS

HOSTS=set(BOOTSTRAP_HOSTS)|{'assistant-s3-pa.googleapis.com','connectivitycheck.gstatic.com'}
CERT_REASONS={'TLSV1_ALERT_UNKNOWN_CA','SSLV3_ALERT_CERTIFICATE_UNKNOWN','CERTIFICATE_VERIFY_FAILED'}
_cache={};_lock=threading.Lock()

def _logged_events(root,key):
    empty={'failures':[],'successes':{}}
    if not re.fullmatch('[a-f0-9]{16}',key):return empty
    path=Path(root).parent/'logs'/('device_transport_'+key+'.log')
    try:stat=path.stat();stamp=(stat.st_mtime_ns,stat.st_size)
    except OSError:return empty
    with _lock:
        cached=_cache.get(str(path))
        if cached and cached[0]==stamp:return cached[1]
    found={};successes={}
    for line in tail_lines(path,limit=1200,byte_limit=131072):
        match=re.search(r'\[speaker-transport\] speaker='+re.escape(key)+r' host=([a-z0-9.-]+) tls_reason=([A-Z0-9_]+)',line)
        accepted=None
        if '[s3-offline] START connection=' in line:accepted='assistant-s3-pa.googleapis.com'
        elif '[bootstrap-request]' in line:
            host=re.search(r'host=([a-z0-9.-]+)',line);accepted=host[1] if host else None
        elif '[connectivity-probe] transport=https' in line:accepted='connectivitycheck.gstatic.com'
        if not (match and match[1] in HOSTS and match[2] in CERT_REASONS) and accepted not in HOSTS:continue
        try:at=datetime.fromisoformat(line[:23].replace(',','.')).timestamp()
        except ValueError:continue
        if accepted in HOSTS:successes[accepted]=max(at,successes.get(accepted,0))
        else:found[match[1]]={'host':match[1],'reason':match[2],'at':at}
    result={'failures':list(found.values()),'successes':successes}
    with _lock:
        if len(_cache)>256:_cache.clear()
        _cache[str(path)]=(stamp,result)
    return result

def health_for(item,root):
    setup=item.get('setup',{});req=setup.get('requirements',{});issues=[];runtime=item.get('status')
    if item.get('driver')=='primary':return {'state':'unknown','severity':'neutral','runtime_active':runtime=='active','issues':[]}
    if not req:
        from setup_tls import cached_audit
        from setup_public_config import ready
        req={'tls':cached_audit(root)['ready'],'private_config':False,'public_config':ready(root),'transport_test':False}
    def add(code,message,action,severity='warning',**data):issues.append({'code':code,'message':message,'action':action,'severity':severity,**data})
    if not req.get('tls'):add('tls_files_missing','Brakuje poprawnego wspólnego zestawu TLS serwera. Przygotowanie głośnika utworzy go automatycznie.','prepare_device')
    if not req.get('private_config'):add('device_oauth_missing','Brakuje własnej konfiguracji rozruchowej/OAuth tego głośnika. Nie naprawia się tego generowaniem certyfikatów.','prepare_device')
    if not req.get('public_config'):add('public_config_missing','Brakuje publicznej konfiguracji rozruchowej. Kreator przygotuje ją wraz z urządzeniem.','prepare_device')
    key=item.get('speaker_id','');report=read_json(Path(root).parent/'runtime/device_tests'/(key+'.json'),{}) if re.fullmatch('[a-f0-9]{16}',key) else {}
    if not isinstance(report,dict):report={}
    events=_logged_events(root,key);failures=events['failures'];last=report.get('last_tls_error',{})
    if isinstance(last,dict):failures=[*failures,last]
    accepted=report.get('last_tls_accepted',{});current={};now=time.time()
    for error in failures:
        host=error.get('host');reason=error.get('reason');at=error.get('at')
        if host not in HOSTS or reason not in CERT_REASONS or not isinstance(at,(int,float)):continue
        started=report.get('started',0)
        if not isinstance(started,(int,float)):started=0
        if at>now or at<started:continue
        if events['successes'].get(host,0)>at:continue
        accepted_at=accepted.get('at',0) if isinstance(accepted,dict) else 0
        if isinstance(accepted_at,(int,float)) and isinstance(accepted,dict) and accepted.get('host')==host and accepted_at>at:continue
        if at>current.get(host,{}).get('at',0):current[host]=error
    voice_ready=runtime=='active' and all(req.get(name) for name in ('tls','private_config','public_config','transport_test'))
    for host,error in sorted(current.items()):
        # Play telemetry is optional for the local voice path; keep its events
        # in transport diagnostics without affecting speaker readiness.
        if host=='play.googleapis.com':continue
        voice=host=='assistant-s3-pa.googleapis.com'
        if not voice and voice_ready:continue
        add('tls_peer_rejected',('Połączenie głosowe' if voice else 'Usługa pomocnicza')+' '+host+': głośnik odrzucił certyfikat. Poprawne pliki TLS nie oznaczają akceptacji przez firmware.','diagnostics','error' if voice else 'warning',host=host,reason=error['reason'],at=error['at'])
    missing=any(issue['action']=='prepare_device' for issue in issues)
    if not missing and not req.get('transport_test'):add('voice_test_required','Konfiguracja jest zapisana, ale brakuje potwierdzonego testu odpowiedzi.','prepare_device')
    network=report.get('network_health',{})
    if not isinstance(network,dict):network={}
    at=network.get('at',0);started=report.get('started',0)
    fresh=type(at) in (int,float) and type(started) in (int,float) and at>=started and 0<=now-at<=30
    slots=network.get('connection_slots',{})
    connected=fresh and network.get('table_present') is True and isinstance(slots,dict) and type(slots.get('voice')) is int and slots['voice']>0
    delivery=read_json(Path(root).parent/'runtime/device_agents'/key/'runtime/voice_delivery.json',{})
    response_at=delivery.get('started',0) if isinstance(delivery,dict) else 0
    response_submitted=isinstance(delivery,dict) and delivery.get('submitted') is True and type(response_at) in (int,float) and type(started) in (int,float) and started<=response_at<=now
    state='preparing' if setup.get('busy') else 'needs_setup' if missing else 'error' if any(i['severity']=='error' for i in issues) else 'warning' if issues else 'ready'
    if state=='ready':
        if runtime!='active':state='inactive'
        elif not connected:
            state='disconnected' if report.get('s3_tls_accepted',0) else 'waiting_voice'
            add('voice_connection_missing','Brak bieżącego połączenia głosowego z głośnikiem.' if fresh else 'Brak świeżego potwierdzenia połączenia głosowego.','diagnostics')
        elif not response_submitted:
            state='awaiting_voice_test'
            add('current_voice_test_required','Połączenie zestawione, ale nie potwierdzono odpowiedzi głosowej po uruchomieniu. Zadaj głośnikowi krótkie pytanie.','diagnostics')
    severity='red' if state=='error' else 'neutral' if state=='inactive' else 'amber' if issues or state=='preparing' else 'green'
    return {'state':state,'severity':severity,'runtime_active':runtime=='active','voice_connected':bool(connected and runtime=='active'),'voice_response_submitted':bool(response_submitted),'configuration_ready':bool(setup.get('configuration_ready')),'issues':issues}
