"""Unprivileged, bounded per-device preparation coordinator."""
import argparse,os,signal,subprocess,sys,time
from pathlib import Path
from panel_data import atomic_json,read_json
from speaker_setup import folder,MESSAGES,ERRORS,requirements,mcp_configured

class SetupFailure(Exception):
    def __init__(self,code):self.code=code
class Cancelled(Exception):pass

class Flow:
    def __init__(self,root,key,job):
        self.root=Path(root);self.key=key;self.directory=folder(root,key);self.job=job
        self.request=read_json(self.directory/'request.json',{});self.state=read_json(self.directory/'state.json',{})
        baseline=read_json(self.root.parent/'runtime/device_tests'/(key+'.json'),{})
        baseline=baseline if isinstance(baseline,dict) else {}
        self.state.setdefault('diagnostic_baseline',{name:baseline.get(name,0) for name in ('started','s3_tls_accepted','audio_requests','response_submitted')})
        if self.request.get('id')!=job or self.state.get('id')!=job:raise SetupFailure('identity_changed')
        self.deadline=time.monotonic()+900;self.helper=None;self.profile=None
        self.was_active=False;self.owned_transport=False;self.success=False
    def save(self,phase=None,**values):
        if phase:
            prompt='awaiting_voice_after_restart' if phase=='awaiting_voice' and self.state.get('restart_required') is True else phase
            self.state.update(phase=phase,message=MESSAGES.get(prompt,ERRORS.get(values.get('error_code'),'Przygotowanie nie powiodło się.')))
        self.state.update(values,updated=time.time(),pid=os.getpid());atomic_json(self.directory/'state.json',self.state)
        try:
            from speaker_setup_diagnostics import record
            record(self.root,self.key,self.state)
        except Exception:pass  # Optional diagnostics cannot interrupt setup.
    def poll(self):
        if time.monotonic()>=self.deadline:raise SetupFailure('timeout')
        path=self.directory/'command.json';command=read_json(path,{})
        if command:
            path.unlink(missing_ok=True)
            if command.get('id')!=self.job or time.time()-command.get('at',0)>30:return None
            try:
                from speaker_setup_diagnostics import record
                record(self.root,self.key,{**self.state,'updated':time.time(),'user_action':command.get('action')})
            except Exception:pass
            if command.get('action')=='cancel':raise Cancelled()
            return command.get('action')
        return None
    def wait(self,predicate,seconds):
        deadline=min(self.deadline,time.monotonic()+seconds)
        while time.monotonic()<deadline:
            self.poll()
            result=predicate()
            if result:return result
            self.save();time.sleep(.4)
        raise SetupFailure('timeout')
    def profile_now(self):return read_json(self.root.parent/'runtime/device_profiles'/(self.key+'.json'),{})
    def report(self):return read_json(self.root.parent/'runtime/device_tests'/(self.key+'.json'),{})
    def network(self):return read_json(self.root.parent/'runtime/device_tests'/(self.key+'.network.json'),{})
    def check_identity(self):
        current=self.profile_now()
        if self.profile and any(current.get(k)!=self.profile.get(k) for k in ('id','mac','model','ip')):raise SetupFailure('identity_changed')
    def stop_helper(self):
        if self.helper is None:return
        if self.helper.poll() is None:
            self.helper.terminate()
            try:self.helper.wait(timeout=5)
            except subprocess.TimeoutExpired:self.helper.kill();self.helper.wait(timeout=3)
        # A forced helper exit must not leave a usable bridge.
        directory=self.root.parent/'runtime/device_bootstrap'/self.key;bridge=directory/'registration_capture_bridge.json'
        info=read_json(bridge,{})
        if info.get('pid')==self.helper.pid:bridge.unlink(missing_ok=True)
        self.helper=None
    def run(self):
        from device_onboarding import preflight,request,key_for,DeviceConnectionError,DeviceIdentityChanged,DeviceDiscoveryRequired
        from device_agent_environment import binding_for
        from managed_oauth_capture import prepare_directory,CAPTURE_SECONDS
        from setup_tls import ensure,TLSSetupError
        self.save('checking')
        current=self.profile_now();self.was_active=current.get('state')=='active'
        if self.was_active:
            from managed_oauth_capture import verified_profile
            self.profile=verified_profile(self.root,self.key)
        else:
            try:
                try:self.profile=preflight(self.request['device_id'],self.root)
                except DeviceDiscoveryRequired:
                    self.save('scanning')
                    from panel_discovery import scan
                    try:scan(self.root)
                    except Exception:raise SetupFailure('needs_discovery') from None
                    self.profile=preflight(self.request['device_id'],self.root)
            except DeviceDiscoveryRequired:raise SetupFailure('needs_discovery') from None
            except DeviceConnectionError:raise SetupFailure('device_unreachable') from None
            except DeviceIdentityChanged:raise SetupFailure('identity_changed') from None
        if self.profile['id']!=self.request['device_id'] or key_for(self.profile['id'])!=self.key:raise SetupFailure('identity_changed')
        standalone=self.request.get('standalone',False)
        if self.was_active and bool(self.profile.get('standalone'))!=standalone:raise SetupFailure('stop_before_mode_change')
        if standalone:
            self.profile.update(standalone=True,room='',agent_available=True)
        else:self.profile.pop('standalone',None)
        atomic_json(self.root.parent/'runtime/device_profiles'/(self.key+'.json'),self.profile)
        self.save('preparing_tls')
        try:tls=ensure(self.root,automatic=True,progress=lambda message:self.save('preparing_tls',message=message))
        except TLSSetupError as error:raise SetupFailure(error.code)
        self.save(checks={'device':True,'tls':tls['ready'],'tls_generated':len(tls['prepared_hosts']),'tls_host_count':tls.get('host_count')})
        prepare_directory(self.root,self.key,self.profile)
        self.save('binding')
        try:binding_for(self.profile,self.root)
        except ValueError:
            if not mcp_configured(self.root):raise SetupFailure('ha_mcp_missing')
            try:
                from speaker_ha_binding import bind
                bind(self.profile,self.root)
            except Exception as error:
                from speaker_ha_binding import HABindingError
                if isinstance(error,HABindingError):raise SetupFailure(error.code) from None
                raise SetupFailure('needs_ha') from None
        from setup_public_config import ensure as prepare_public
        try:prepare_public(self.root,self.request['allow_google'])
        except Exception:raise SetupFailure('needs_public_config') from None
        checks=requirements(self.profile,self.root)
        if not checks['public_config']:raise SetupFailure('needs_public_config')
        if not checks['private_config'] and not self.request['allow_google']:raise SetupFailure('google_not_allowed')
        self.save('starting',checks={**self.state['checks'],**checks})
        old=self.report().get('started',0)
        # A check of an active speaker must not tear down its healthy S3 session.
        if not self.was_active:request('start_setup',self.profile['id'],self.root);self.owned_transport=True
        def ready():
            report=self.report()
            if not self.was_active and report.get('started',0)<=old:return False
            if report.get('state')=='failed':raise SetupFailure('transport_failed')
            return report.get('state') in ('active','testing') and self.network().get('running') and self.network().get('updated',0)>=report.get('started',0)
        self.wait(ready,70);self.check_identity()
        if not checks['private_config']:
            self.save('awaiting_restart',restart_required=True)
            while self.poll()!='bootstrap':self.save();time.sleep(.4)
            self.save('starting_capture')
            helper_log=open(self.directory/'capture.log','ab',buffering=0)
            try:
                self.helper=subprocess.Popen([sys.executable,'-u','-B',str(self.root/'managed_oauth_capture.py'),'--key',self.key,'--seconds',str(CAPTURE_SECONDS)],stdin=subprocess.DEVNULL,stdout=helper_log,stderr=helper_log,start_new_session=True)
            finally:helper_log.close()
            capture_dir=self.root.parent/'runtime/device_bootstrap'/self.key
            def armed():
                if self.helper.poll() is not None:raise SetupFailure('capture_failed')
                info=read_json(capture_dir/'registration_capture_bridge.json',{})
                return info.get('pid')==self.helper.pid
            self.wait(armed,65);self.save('capturing',remaining_seconds=CAPTURE_SECONDS)
            deadline=time.monotonic()+CAPTURE_SECONDS;report={}
            while time.monotonic()<deadline:
                self.poll();self.check_identity()
                report=read_json(capture_dir/'registration_capture_ready.json',{})
                self.save(remaining_seconds=max(0,int(deadline-time.monotonic())),google_requests=report.get('upstream_requests',0))
                if requirements(self.profile,self.root)['private_config']:break
                if report.get('registration_upstream_requests',report.get('upstream_requests',0))==0 and time.monotonic()>deadline-CAPTURE_SECONDS+60:
                    self.save(message=ERRORS['capture_wait_hint'])
                if self.helper.poll() is not None:raise SetupFailure('capture_no_oauth' if report.get('registration_upstream_requests',report.get('upstream_requests',0))==0 else 'capture_failed')
                time.sleep(.4)
            else:raise SetupFailure('capture_no_oauth' if report.get('registration_upstream_requests',report.get('upstream_requests',0))==0 else 'capture_failed')
            self.stop_helper();checks=requirements(self.profile,self.root)
        self.save('awaiting_voice',checks={**self.state['checks'],**checks},remaining_seconds=120)
        baseline=self.report().get('response_submitted',0)
        audio_baseline=self.report().get('audio_requests',0)
        # A one-shot test may already have answered during bootstrap.
        if not self.was_active:baseline=0;audio_baseline=0
        voice_started=time.monotonic();voice_deadline=voice_started+120;reconnect_hint=False
        def voice_connected(report):
            slots=report.get('network_health',{}).get('connection_slots',{})
            if 'voice' in slots:return slots['voice']>0
            return report.get('s3_tls_accepted',0)>0
        def submitted():
            nonlocal reconnect_hint,voice_deadline
            self.check_identity();report=self.report()
            if report.get('state')=='failed':raise SetupFailure('transport_failed')
            now=time.monotonic();elapsed=now-voice_started
            if now>=voice_deadline:raise SetupFailure('timeout')
            self.save(remaining_seconds=max(0,int(voice_deadline-now)))
            if report.get('s3_tls_accepted',0)>0 and report.get('response_submitted',0)>baseline:return True
            if elapsed>=15 and not voice_connected(report) and not reconnect_hint:
                voice_deadline=min(voice_started+300,now+180)
                self.save('awaiting_reconnect',message=ERRORS['voice_reconnect_hint'],restart_required=True,remaining_seconds=max(0,int(voice_deadline-now)))
                reconnect_hint=True
            elif reconnect_hint and voice_connected(report):
                self.save('awaiting_voice',message=MESSAGES['awaiting_voice_after_restart'])
                reconnect_hint=False
            return False
        try:self.wait(submitted,300)
        except SetupFailure as error:
            if error.code!='timeout':raise
            report=self.report()
            if not voice_connected(report):raise SetupFailure('voice_connection_missing') from None
            if report.get('audio_requests',0)<=audio_baseline:raise SetupFailure('voice_audio_missing') from None
            raise SetupFailure('voice_response_missing') from None
        self.save('awaiting_confirmation',checks={**self.state['checks'],'native_response':True})
        while True:
            action=self.poll()
            if action=='confirm':break
            if action=='reject':raise SetupFailure('test_rejected')
            self.save();time.sleep(.4)
        self.check_identity();self.save('activating')
        if not self.was_active:
            request('promote_setup',self.profile['id'],self.root)
            self.wait(lambda:self.profile_now().get('state')=='active' and self.profile_now().get('desired_mode')=='agent',20)
        self.success=True;self.save('ready',confirmed_at=time.time(),remaining_seconds=0)
    def cleanup(self):
        self.stop_helper()
        if self.owned_transport and not self.success:
            from device_onboarding import request
            try:request('stop_test',self.profile['id'],self.root)
            except Exception:pass

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',required=True,type=Path);parser.add_argument('--key',required=True);parser.add_argument('--job',required=True);args=parser.parse_args()
    os.umask(0o077)
    # Avoid racing the API's PID publication.
    deadline=time.monotonic()+5
    while read_json(folder(args.root,args.key)/'state.json',{}).get('pid')!=os.getpid():
        if time.monotonic()>deadline:raise RuntimeError('Setup job PID was not recorded')
        time.sleep(.05)
    flow=Flow(args.root,args.key,args.job)
    def stop(*args):raise Cancelled()
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    try:flow.run()
    except Cancelled:flow.save('cancelled')
    except SetupFailure as error:flow.save('error',error_code=error.code,message=ERRORS.get(error.code,ERRORS['setup_failed']))
    except Exception as error:flow.save('error',error_code='setup_failed',message=ERRORS['setup_failed'],error_type=type(error).__name__)
    finally:flow.cleanup()

if __name__=='__main__':main()
