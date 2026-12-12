import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from panel_data import atomic_json
from device_onboarding import key_for
from speaker_setup import status,command,start
from speaker_setup_worker import Flow,SetupFailure,Cancelled

class SetupStateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'app';self.root.mkdir()
        self.key=key_for('device');self.directory=self.root.parent/'runtime/speaker_setup'/self.key;self.directory.mkdir(parents=True)
    def test_public_status_never_returns_private_job_fields(self):
        atomic_json(self.directory/'state.json',{'id':'job','phase':'awaiting_restart','updated':time.time(),'token':'PRIVATE','pid':999,'secret':'PRIVATE'})
        value=status(self.root,self.key)
        self.assertNotIn('PRIVATE',json.dumps(value));self.assertNotIn('pid',value)
        self.assertTrue(value['actions']['bootstrap']);self.assertFalse(value['actions']['confirm'])
    def test_missing_mcp_is_visible_but_allows_explicit_standalone_preparation(self):
        with patch('speaker_setup.mcp_configured',return_value=False):value=status(self.root,self.key)
        self.assertFalse(value['mcp_configured']);self.assertTrue(value['actions']['start'])
        self.assertIn('adres serwera MCP',value['ha_notice'])
    def test_configured_mcp_does_not_claim_connectivity_or_hide_other_errors(self):
        atomic_json(self.directory/'state.json',{'phase':'error','error_code':'ha_cast_missing','message':'Cast missing'})
        with patch('speaker_setup.mcp_configured',return_value=True):value=status(self.root,self.key)
        self.assertTrue(value['mcp_configured']);self.assertTrue(value['actions']['start'])
        self.assertEqual(value['error_code'],'ha_cast_missing')
    def test_stale_job_cannot_receive_new_commands(self):
        atomic_json(self.directory/'state.json',{'id':'new-job','phase':'awaiting_confirmation','updated':time.time()})
        with self.assertRaises(ValueError):command(self.root,self.key,'old-job','confirm')
        self.assertFalse((self.directory/'command.json').exists())
    def test_confirmation_is_impossible_before_response_stage(self):
        atomic_json(self.directory/'state.json',{'id':'job','phase':'capturing','updated':time.time()})
        with self.assertRaises(ValueError):command(self.root,self.key,'job','confirm')
    def test_only_one_job_is_started_for_double_clicks(self):
        speaker={'driver':'managed','speaker_id':self.key,'discovery_id':'device'}
        process=Mock(pid=123)
        with patch('speaker_registry.resolve',return_value=speaker),patch('device_onboarding.manager_ready',return_value=True),patch('speaker_setup.subprocess.Popen',return_value=process) as launch,patch('speaker_setup.alive',return_value=True):
            start(self.root,self.key,True)
            with self.assertRaises(ValueError):start(self.root,self.key,True)
        launch.assert_called_once()

class SetupFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'app';self.root.mkdir()
        self.key=key_for('device');self.directory=self.root.parent/'runtime/speaker_setup'/self.key;self.directory.mkdir(parents=True)
        self.profile={'id':'device','key':self.key,'mac':'02:00:00:00:00:10','ip':'192.168.50.30','model':'Google Nest Mini','state':'checked'}
        atomic_json(self.directory/'request.json',{'id':'job','key':self.key,'device_id':'device','allow_google':False})
        atomic_json(self.directory/'state.json',{'id':'job','phase':'queued','updated':time.time()})
        self.flow=Flow(self.root,self.key,'job');self.report={'started':0,'state':'finished'}
    def patches(self,private=True):
        from contextlib import ExitStack
        stack=ExitStack();self.addCleanup(stack.close)
        stack.enter_context(patch('speaker_setup_worker.mcp_configured',return_value=True))
        stack.enter_context(patch('device_onboarding.preflight',side_effect=lambda *a,**k:dict(self.profile)))
        stack.enter_context(patch('device_agent_environment.binding_for',return_value={}))
        stack.enter_context(patch('managed_oauth_capture.prepare_directory',return_value=self.directory))
        stack.enter_context(patch('setup_tls.ensure',return_value={'ready':True,'prepared_hosts':[]}))
        stack.enter_context(patch('setup_public_config.ensure',return_value={'ready':True}))
        stack.enter_context(patch('speaker_setup_worker.requirements',return_value={'private_config':private,'public_config':True,'transport_test':True}))
        self.flow.profile_now=lambda:dict(self.profile);self.flow.report=lambda:dict(self.report)
        self.flow.network=lambda:{'running':True,'updated':time.time()}
        return stack
    def test_expired_discovery_recovers_without_restarting_the_wizard(self):
        from device_onboarding import DeviceDiscoveryRequired
        self.patches();action=self.drive()
        with patch('device_onboarding.preflight',side_effect=[DeviceDiscoveryRequired('stale'),dict(self.profile)]),patch('panel_discovery.scan') as scan,patch('device_onboarding.request',side_effect=action):
            self.flow.run()
        scan.assert_called_once_with(self.root);self.assertEqual(self.flow.state['phase'],'ready')
    def test_expired_discovery_is_refreshed_once_and_keeps_exact_device_identity(self):
        from device_onboarding import DeviceDiscoveryRequired
        self.patches()
        with patch('device_onboarding.preflight',side_effect=[DeviceDiscoveryRequired('stale'),DeviceDiscoveryRequired('missing')]) as check,patch('panel_discovery.scan') as scan:
            with self.assertRaises(SetupFailure) as error:self.flow.run()
        self.assertEqual(error.exception.code,'needs_discovery');scan.assert_called_once_with(self.root)
        self.assertEqual([call.args[0] for call in check.call_args_list],['device','device'])
        self.assertFalse((self.root.parent/'runtime/device_profiles'/(self.key+'.json')).exists())
    def drive(self,confirm='confirm'):
        self.flow.poll=lambda:confirm
        def wait(predicate,seconds):
            if self.flow.state['phase']=='awaiting_voice':self.report.update(s3_tls_accepted=1,response_submitted=1)
            self.assertTrue(predicate())
            return True
        self.flow.wait=wait
        def action(name,device,root):
            self.assertEqual(device,'device');self.assertEqual(root,self.root)
            if name=='start_setup':self.report.update(started=1,state='testing',mode='setup');self.profile['state']='testing'
            elif name=='stop_test':self.profile['state']='checked'
            elif name=='promote_setup':self.profile.update(state='active',desired_mode='agent')
        return action
    def test_new_prepared_device_enables_agent_only_after_success_and_confirmation(self):
        self.patches();action=self.drive()
        with patch('device_onboarding.request',side_effect=action) as request:
            self.flow.run();self.flow.cleanup()
        self.assertEqual([c.args[0] for c in request.call_args_list],['start_setup','promote_setup'])
        self.assertEqual(self.flow.state['phase'],'ready')
    def test_missing_cast_integration_has_specific_error_before_transport(self):
        self.patches()
        from speaker_ha_binding import HABindingError
        with patch('device_agent_environment.binding_for',side_effect=ValueError('not bound')),patch('speaker_ha_binding.bind',side_effect=HABindingError('ha_cast_missing')),patch('device_onboarding.request') as request:
            with self.assertRaises(SetupFailure) as caught:self.flow.run()
        self.assertEqual(caught.exception.code,'ha_cast_missing');request.assert_not_called()
    def test_missing_mcp_has_specific_error_before_transport_or_download(self):
        self.patches()
        with patch('device_agent_environment.binding_for',side_effect=ValueError),patch('speaker_setup_worker.mcp_configured',return_value=False),patch('speaker_ha_binding.bind') as bind,patch('device_onboarding.request') as request,patch('setup_public_config.ensure') as download:
            with self.assertRaises(SetupFailure) as caught:self.flow.run()
        self.assertEqual(caught.exception.code,'ha_mcp_missing')
        bind.assert_not_called();request.assert_not_called();download.assert_not_called()
    def test_explicit_standalone_skips_ha_but_requires_voice_confirmation(self):
        self.patches();action=self.drive();self.flow.request['standalone']=True
        from device_agent_environment import binding_for
        with patch('device_agent_environment.binding_for',side_effect=binding_for),patch('speaker_ha_binding.bind') as bind,patch('device_onboarding.request',side_effect=action):
            self.flow.run()
        bind.assert_not_called();self.assertEqual(self.flow.state['phase'],'ready')
        saved=json.loads((self.root.parent/'runtime/device_profiles'/(self.key+'.json')).read_text())
        self.assertTrue(saved['standalone']);self.assertTrue(saved['agent_available'])
    def test_missing_google_permission_fails_before_interception(self):
        self.patches(private=False)
        with patch('device_onboarding.request') as request:
            with self.assertRaises(SetupFailure) as caught:self.flow.run()
        self.assertEqual(caught.exception.code,'google_not_allowed');request.assert_not_called()
    def test_missing_private_config_uses_bounded_capture_before_confirmation(self):
        self.patches(private=False);self.flow.request['allow_google']=True
        action=self.drive();self.flow.poll=lambda:{'awaiting_restart':'bootstrap','awaiting_confirmation':'confirm'}.get(self.flow.state['phase'])
        self.flow.stop_helper=Mock()
        helper=Mock(pid=321);helper.poll.return_value=None
        private=[False]
        def requirements(*args):
            if self.flow.state['phase']=='capturing':private[0]=True
            return {'private_config':private[0],'public_config':True,'transport_test':True}
        original_wait=self.flow.wait
        def wait(predicate,seconds):
            if self.flow.state['phase']=='starting_capture':
                path=self.root.parent/'runtime/device_bootstrap'/self.key/'registration_capture_bridge.json'
                atomic_json(path,{'pid':321})
            return original_wait(predicate,seconds)
        self.flow.wait=wait
        with patch('speaker_setup_worker.requirements',side_effect=requirements),patch('speaker_setup_worker.subprocess.Popen',return_value=helper) as launch,patch('device_onboarding.request',side_effect=action):
            self.flow.run()
        command=launch.call_args.args[0]
        self.assertEqual(command[-4:],['--key',self.key,'--seconds','300'])
        self.assertEqual(self.flow.state['phase'],'ready');self.assertTrue(private[0])
    def test_voice_rejection_never_enables_agent(self):
        self.patches();action=self.drive(confirm='reject')
        with patch('device_onboarding.request',side_effect=action) as request:
            with self.assertRaises(SetupFailure):self.flow.run()
            self.flow.cleanup()
        self.assertNotIn('promote_setup',[c.args[0] for c in request.call_args_list])
        self.assertEqual(request.call_args_list[-1].args[0],'stop_test')
    def test_cancel_during_wait_is_prompt_and_scoped(self):
        atomic_json(self.directory/'command.json',{'id':'job','action':'cancel','at':time.time()})
        with self.assertRaises(Cancelled):self.flow.wait(lambda:False,60)
    def test_identity_change_cannot_be_ignored(self):
        self.flow.profile=self.profile
        self.flow.profile_now=lambda:{**self.profile,'mac':'02:00:00:00:00:20'}
        with self.assertRaises(SetupFailure):self.flow.check_identity()

    def test_existing_configuration_voice_check_does_not_instruct_a_power_restart(self):
        from speaker_setup import MESSAGES
        self.flow.save('awaiting_voice')
        self.assertEqual(self.flow.state['message'],MESSAGES['awaiting_voice'])
        self.assertFalse(self.flow.state.get('restart_required',False))

    def test_restart_instruction_is_preserved_only_after_required_bootstrap_restart(self):
        from speaker_setup import MESSAGES,status
        self.flow.save('awaiting_restart',restart_required=True)
        self.flow.save('capturing')
        self.flow.save('awaiting_voice')
        with patch('speaker_setup.mcp_configured',return_value=False):public=status(self.root,self.key)
        self.assertTrue(public['restart_required'])
        self.assertEqual(public['message'],MESSAGES['awaiting_voice_after_restart'])

    def test_check_of_active_speaker_reuses_worker_and_requires_a_new_response(self):
        self.profile.update(state='active',desired_mode='agent')
        self.report.update(started=1,state='active',s3_tls_accepted=1,response_submitted=7)
        self.patches()
        self.flow.poll=lambda:'confirm'
        def wait(predicate,seconds):
            if self.flow.state['phase']=='awaiting_voice':
                self.assertFalse(predicate(),'historical response must not complete a new check')
                self.report['response_submitted']=8
            self.assertTrue(predicate())
        self.flow.wait=wait
        with patch('managed_oauth_capture.verified_profile',return_value=dict(self.profile)),patch('device_onboarding.request') as request:
            self.flow.run();self.flow.cleanup()
        request.assert_not_called();self.assertEqual(self.flow.state['phase'],'ready')

    def test_voice_timeout_distinguishes_missing_connection_audio_and_response(self):
        self.patches();action=self.drive()
        def wait(predicate,seconds):
            if self.flow.state['phase']=='awaiting_voice':raise SetupFailure('timeout')
            self.assertTrue(predicate())
        self.flow.wait=wait
        with patch('device_onboarding.request',side_effect=action):
            with self.assertRaises(SetupFailure) as error:self.flow.run()
        self.assertEqual(error.exception.code,'voice_connection_missing')
        # Classify subsequent independent attempts using their current evidence.
        for report,code in [({'s3_tls_accepted':1,'audio_requests':0},'voice_audio_missing'),({'s3_tls_accepted':1,'audio_requests':1},'voice_response_missing')]:
            self.report.update(started=0,state='finished',**report);self.profile.update(state='checked')
            with patch('device_onboarding.request',side_effect=action):
                with self.assertRaises(SetupFailure) as error:self.flow.run()
            self.assertEqual(error.exception.code,code)

    def test_reconnect_hint_is_shown_only_when_voice_connection_is_missing(self):
        from speaker_setup import ERRORS,MESSAGES
        self.profile.update(state='active',desired_mode='agent')
        self.report.update(started=1,state='active',s3_tls_accepted=1,response_submitted=3,network_health={'connection_slots':{'voice':0}})
        self.patches();self.flow.poll=lambda:'confirm'
        def wait(predicate,seconds):
            if self.flow.state['phase']=='awaiting_voice':
                with patch('speaker_setup_worker.time.monotonic',return_value=time.monotonic()+20):
                    self.assertFalse(predicate())
                self.assertEqual(self.flow.state['message'],ERRORS['voice_reconnect_hint'])
                self.assertEqual(self.flow.state['phase'],'awaiting_reconnect')
                self.report['network_health']['connection_slots']['voice']=1
                self.assertFalse(predicate())
                self.assertEqual(self.flow.state['message'],MESSAGES['awaiting_voice_after_restart'])
                self.report['response_submitted']=4
            self.assertTrue(predicate())
        self.flow.wait=wait
        with patch('managed_oauth_capture.verified_profile',return_value=dict(self.profile)),patch('device_onboarding.request') as request:
            self.flow.run()
        request.assert_not_called()

    def test_failed_or_cancelled_check_never_stops_an_already_active_speaker(self):
        self.profile.update(state='active',desired_mode='agent')
        self.report.update(started=1,state='active',s3_tls_accepted=1,response_submitted=7)
        self.patches()
        def wait(predicate,seconds):
            if self.flow.state['phase']=='awaiting_voice':raise Cancelled()
            self.assertTrue(predicate())
        self.flow.wait=wait
        with patch('managed_oauth_capture.verified_profile',return_value=dict(self.profile)),patch('device_onboarding.request') as request:
            with self.assertRaises(Cancelled):self.flow.run()
            self.flow.cleanup()
        request.assert_not_called();self.assertEqual(self.profile['state'],'active');self.assertEqual(self.profile['desired_mode'],'agent')

    def test_missing_voice_connection_wait_remains_bounded_even_after_reconnect_hint(self):
        from speaker_setup import ERRORS
        self.patches();action=self.drive();begin=time.monotonic()
        def wait(predicate,seconds):
            if self.flow.state['phase']=='awaiting_voice':
                with patch('speaker_setup_worker.time.monotonic',return_value=begin+20):
                    self.assertFalse(predicate())
                self.assertEqual(self.flow.state['message'],ERRORS['voice_reconnect_hint'])
                self.assertLessEqual(self.flow.state['remaining_seconds'],180)
                with patch('speaker_setup_worker.time.monotonic',return_value=begin+301):
                    predicate()
                self.fail('voice test must time out')
            self.assertTrue(predicate())
        self.flow.wait=wait
        with patch('device_onboarding.request',side_effect=action):
            with self.assertRaises(SetupFailure) as error:self.flow.run()
        self.assertEqual(error.exception.code,'voice_connection_missing')

    def test_diagnostic_failure_does_not_interrupt_durable_setup_progress(self):
        with patch('speaker_setup_diagnostics.record',side_effect=RuntimeError('synthetic diagnostic failure')):
            self.flow.save('checking')
        saved=json.loads((self.directory/'state.json').read_text())
        self.assertEqual(saved['phase'],'checking')
