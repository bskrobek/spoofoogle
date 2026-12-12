import datetime,json,os,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from panel_data import atomic_json
from device_onboarding import key_for
from speaker_setup_diagnostics import report,record,MAX_EVENTS,MAX_JSON

class SetupDiagnosticTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  service_patch=patch('panel_data.services',return_value={'mini-panel.service':{'state':'active'},'mini-device-manager.service':{'state':'active'}});service_patch.start();self.addCleanup(service_patch.stop)
  self.project=Path(self.temp.name);self.root=self.project/'app';self.root.mkdir()
  self.ident='synthetic-private-device';self.key=key_for(self.ident)
  self.directory=self.project/'runtime/speaker_setup'/self.key;self.directory.mkdir(parents=True)
  self.profile=self.project/'runtime/device_profiles'/(self.key+'.json')
  self.state={'id':'synthetic-private-job','phase':'capturing','created':time.time()-10,'updated':time.time(),'checks':{'tls':True,'public_config':True,'private_config':False},'message':'private setup text'}
  atomic_json(self.profile,{'id':self.ident,'name':'private speaker name','room':'private room','mac':'02:00:00:00:00:10','ip':'10.42.0.17','model':'Google Nest Mini'})
  atomic_json(self.directory/'state.json',self.state)
  atomic_json(self.root/'panel_devices.json',{'devices':[{'id':self.ident,'name':'private speaker name','ip':'10.42.0.17','firmware':{'cast_version':'3.78.540761','build_number':'540761','token':'private firmware token'}}]})
  (self.project/'VERSION').write_text('0.8.0-alpha.3\n')
  self.bootstrap=self.project/'runtime/device_bootstrap'/self.key;self.bootstrap.mkdir(parents=True)
  self.helper=self.bootstrap/'registration_capture_ready.json'
 def log(self,lines):
  path=self.project/'logs'/('device_transport_'+self.key+'.log');path.parent.mkdir(exist_ok=True)
  stamp=datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S,%f')[:23]
  path.write_text('\n'.join(stamp+' '+line for line in lines));return path
 def test_export_uses_only_allowlisted_fields_not_raw_data_or_credentials(self):
  atomic_json(self.helper,{'ready':True,'capture_saved':False,'registration_upstream_requests':0,'baseconfig_upstream_requests':1,'last_upstream_status':403,'last_error_type':'HTTPError','token':'private bridge token','port':1234})
  (self.bootstrap/'owned_oauth.body.bin').write_bytes(b'private oauth body')
  (self.bootstrap/'registration_capture_bridge.json').write_text('{"token":"private bridge token"}')
  (self.project/'runtime/panel_auth.json').write_text('{"password":"private panel password"}')
  (self.root/'assistant_secrets.json').write_text('{"mcp_url":"http://private-host/private-url","key":"private api key"}')
  self.log(['[bootstrap-request] host=clients3.google.com endpoint=baseconfig method=GET status=200 operation=live_google_baseconfig',
   '[speaker-transport] speaker=private speaker name host=gcm-http.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA',
   'private transcript and private oauth body path=/private-url auth=private api key',
   '[bootstrap-request] host=private-host endpoint=private_endpoint method=private_method status=200 operation=private_operation'])
  record(self.root,self.key,self.state)
  value=report(self.root,self.key);text=json.dumps(value)
  for private in (self.ident,self.key,'synthetic-private-job','private speaker name','private room','10.42.0.17','02:00:00:00:00:10','private oauth body','private transcript','private bridge token','private-host','private-url','private api key','private panel password','private firmware token','private_endpoint','private_operation',str(self.project)):
   self.assertNotIn(private,text)
  self.assertEqual(value['speaker']['generation'],2);self.assertEqual(value['speaker']['firmware']['cast_version'],'3.78.540761')
  self.assertEqual(value['capture']['last_http_status'],403);self.assertEqual(value['assessment']['primary_code'],'capture_helper_error')
  self.assertIn('auxiliary_tls_rejection_observed',value['assessment']['findings']);self.assertNotIn('s3_tls_rejection_observed',value['assessment']['findings'])
  self.assertFalse(value['privacy']['raw_logs_included']);self.assertEqual(value['timeline'][0]['attempt'],1)
 def test_no_network_probe_or_service_change_is_performed(self):
  with patch('socket.create_connection',side_effect=AssertionError('no network')),patch('subprocess.run',side_effect=AssertionError('no commands')):
   self.assertEqual(report(self.root,self.key)['assessment']['primary_code'],'oauth_missing')
 def test_previous_capture_error_is_not_a_current_attempt_failure(self):
  self.state.update(phase='awaiting_voice',checks={'private_config':True});atomic_json(self.directory/'state.json',self.state)
  atomic_json(self.helper,{'last_error_type':'HTTPError','capture_saved':False});os.utime(self.helper,(1,1))
  value=report(self.root,self.key);self.assertFalse(value['capture']['current_attempt']);self.assertEqual(value['assessment']['primary_code'],'setup_in_progress')
 def test_old_log_lines_are_excluded_from_current_attempt(self):
  path=self.log(['[speaker-transport] host=assistant-s3-pa.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA'])
  path.write_text('2000-01-01 00:00:00,000 [speaker-transport] host=assistant-s3-pa.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA\n')
  self.assertEqual(report(self.root,self.key)['transport']['tls_rejections'],[])
 def test_s3_rejection_is_separate_from_auxiliary_rejections(self):
  self.log(['[speaker-transport] host=assistant-s3-pa.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA'])
  self.assertIn('s3_tls_rejection_observed',report(self.root,self.key)['assessment']['findings'])
 def test_historical_response_counters_do_not_claim_current_setup_success(self):
  atomic_json(self.project/'runtime/device_tests'/(self.key+'.json'),{'response_submitted':99,'s3_tls_accepted':20})
  self.state.update(phase='awaiting_voice',checks={'private_config':True});atomic_json(self.directory/'state.json',self.state)
  self.assertEqual(report(self.root,self.key)['assessment']['primary_code'],'setup_in_progress')
 def test_history_deduplicates_polling_but_keeps_phase_and_check_changes(self):
  record(self.root,self.key,self.state)
  record(self.root,self.key,{**self.state,'updated':time.time(),'remaining_seconds':90})
  record(self.root,self.key,{**self.state,'phase':'awaiting_voice','checks':{'private_config':True}})
  timeline=report(self.root,self.key)['timeline'];self.assertEqual([x['phase'] for x in timeline],['capturing','awaiting_voice'])
 def test_history_is_bounded_and_attempt_ids_are_anonymized(self):
  for index in range(MAX_EVENTS+5):record(self.root,self.key,{**self.state,'id':'attempt-'+str(index),'phase':'checking'})
  value=report(self.root,self.key);self.assertEqual(len(value['timeline']),MAX_EVENTS)
  self.assertNotIn('attempt-',json.dumps(value));self.assertEqual(value['timeline'][0]['attempt'],1)
  if os.name!='nt':self.assertEqual((self.directory/'diagnostic_events.json').stat().st_mode&0o777,0o600)
 def test_record_failure_cannot_abort_setup(self):
  with patch('speaker_setup_diagnostics.atomic_json',side_effect=OSError('private filesystem error')):record(self.root,self.key,self.state)
 def test_missing_history_and_corrupt_optional_files_still_allow_export(self):
  (self.directory/'diagnostic_events.json').write_text('{broken')
  self.helper.write_text('{broken')
  value=report(self.root,self.key);self.assertFalse(value['setup']['history_available']);self.assertFalse(value['transport']['log_available'])
 def test_nonfinite_and_untrusted_values_are_not_exported(self):
  self.state.update(updated=float('nan'),created=float('inf'),error_code='private error',checks={'tls':'private value','private_config':1})
  atomic_json(self.directory/'state.json',self.state)
  atomic_json(self.helper,{'last_error_type':'private error','last_upstream_status':float('inf'),'registration_upstream_requests':True})
  value=report(self.root,self.key);text=json.dumps(value,allow_nan=False)
  self.assertNotIn('private error',text);self.assertNotIn('private value',text);self.assertEqual(value['setup']['checks'],{})
 def test_path_traversal_is_rejected_before_reading_any_files(self):
  with patch('speaker_setup_diagnostics._read',side_effect=AssertionError('must not read')):
   for key in ('../secret','all','primary','a'*100):
    with self.assertRaises(ValueError):report(self.root,key)
 def test_symlinked_logs_and_history_are_not_followed(self):
  external=self.project.parent/(self.project.name+'-private');external.write_text('private external contents');self.addCleanup(lambda:external.unlink(missing_ok=True))
  log=self.project/'logs'/('device_transport_'+self.key+'.log');log.parent.mkdir(exist_ok=True);log.symlink_to(external)
  history=self.directory/'diagnostic_events.json';history.symlink_to(external)
  record(self.root,self.key,self.state);value=report(self.root,self.key)
  self.assertFalse(value['transport']['log_available']);self.assertEqual(value['timeline'],[]);self.assertEqual(external.read_text(),'private external contents')
 def test_oversized_optional_json_and_logs_are_bounded(self):
  self.helper.write_bytes(b' '* (MAX_JSON+1))
  self.log(['x'*400000])
  self.assertLess(len(json.dumps(report(self.root,self.key))),MAX_JSON)
 def test_unknown_speaker_is_rejected_without_disclosing_paths(self):
  with self.assertRaisesRegex(ValueError,'Nieznany głośnik'):report(self.root,'f'*16)

 def test_attempt_stage_durations_and_stop_reason(self):
  start=time.time()-100;self.state.update(created=start)
  for elapsed,phase in ((0,'queued'),(1,'checking'),(3,'capturing'),(93,'error')):
   value={**self.state,'updated':start+elapsed,'phase':phase,'error_code':'capture_no_oauth' if phase=='error' else None}
   record(self.root,self.key,value)
  atomic_json(self.directory/'state.json',value)
  result=report(self.root,self.key);flow=result['attempt_flow']
  self.assertEqual(flow['stopped_at_phase'],'capturing');self.assertEqual(flow['stages'][2]['duration_seconds'],90)
  self.assertTrue(flow['history_complete_from_start']);self.assertEqual(flow['elapsed_seconds'],93)
  self.assertIn('OAuth',result['summary']['messages']['en'])
 def test_active_recheck_subtracts_historical_audio_and_responses(self):
  worker=self.project/'runtime/device_tests'/(self.key+'.json')
  start=time.time()-200
  self.state['diagnostic_baseline']={'started':start,'s3_tls_accepted':4,'audio_requests':10,'response_submitted':9}
  atomic_json(worker,{'started':start,'s3_tls_accepted':4,'audio_requests':10,'response_submitted':9})
  record(self.root,self.key,self.state)
  first=report(self.root,self.key)['attempt_flow'];self.assertNotIn('responses',first['milestones'])
  atomic_json(worker,{'started':start,'s3_tls_accepted':4,'audio_requests':11,'response_submitted':10})
  self.state['updated']=time.time();record(self.root,self.key,self.state)
  flow=report(self.root,self.key)['attempt_flow'];self.assertIn('responses',flow['milestones']);self.assertEqual(flow['evidence_at_last_event']['responses'],1)
 def test_worker_restart_resets_attempt_counter_baseline(self):
  self.state['diagnostic_baseline']={'started':time.time()-50,'s3_tls_accepted':90,'audio_requests':90,'response_submitted':90}
  atomic_json(self.project/'runtime/device_tests'/(self.key+'.json'),{'started':time.time(),'s3_tls_accepted':1,'audio_requests':2,'response_submitted':2})
  record(self.root,self.key,self.state)
  self.assertEqual(report(self.root,self.key)['attempt_flow']['evidence_at_last_event']['responses'],2)
 def test_observed_capture_evidence_and_user_confirmation_are_preserved(self):
  atomic_json(self.helper,{'ready':True,'registration_upstream_requests':1,'capture_saved':True,'last_upstream_status':200})
  record(self.root,self.key,{**self.state,'user_action':'confirm'})
  atomic_json(self.helper,{'ready':False})
  result=report(self.root,self.key)['attempt_flow'];self.assertIn('oauth_requests',result['milestones']);self.assertEqual(result['user_actions'][0]['action'],'confirm');self.assertTrue(result['evidence_at_last_event']['oauth_saved'])
 def test_finished_attempt_excludes_later_transport_events(self):
  self.state.update(phase='ready',updated=time.time()-5);atomic_json(self.directory/'state.json',self.state)
  self.log(['[speaker-transport] host=play.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA'])
  value=report(self.root,self.key);self.assertEqual(value['transport']['scope'],'last_setup_attempt');self.assertEqual(value['transport']['tls_rejections'],[])
 def test_freshness_does_not_infer_current_connection_from_old_counters(self):
  now=time.time();atomic_json(self.project/'runtime/device_tests'/(self.key+'.json'),{'started':now-50,'s3_tls_accepted':99,'last_s3_at':now-40,'last_audio_at':now-10,'network_health':{'at':now-60,'table_present':True,'connection_slots':{'voice':1}}})
  result=report(self.root,self.key)['voice_freshness'];self.assertIsNone(result['voice_connected']);self.assertTrue(result['audio']['since_worker_start']);self.assertIsNone(result['response']['at_utc'])
 def test_older_history_does_not_pretend_to_be_complete(self):
  record(self.root,self.key,self.state)
  result=report(self.root,self.key);self.assertFalse(result['attempt_flow']['history_complete_from_start']);self.assertEqual(result['schema_version'],2)
 def test_unknown_user_action_and_evidence_strings_are_removed(self):
  record(self.root,self.key,{**self.state,'user_action':'private command','diagnostic_baseline':{'response_submitted':'private baseline'}})
  value=report(self.root,self.key);self.assertNotIn('private command',json.dumps(value));self.assertNotIn('private baseline',json.dumps(value))

 def test_interrupted_worker_is_not_reported_as_still_waiting(self):
  self.state.update(updated=time.time()-60)
  atomic_json(self.directory/'state.json',self.state)
  with patch('speaker_setup.alive',return_value=False):value=report(self.root,self.key)
  self.assertEqual(value['setup']['phase'],'interrupted');self.assertEqual(value['assessment']['primary_code'],'interrupted')
 def test_missing_service_results_and_unknown_status_are_not_fabricated(self):
  with patch('panel_data.services',return_value={'mini-panel.service':{'state':'private service status'}}):value=report(self.root,self.key)
  self.assertIsNone(value['installation']['services']['mini-panel.service']);self.assertNotIn('private service status',json.dumps(value));self.assertFalse(value['installation']['port_ownership_checked'])
 def test_last_attempt_does_not_mix_previous_attempt_milestones(self):
  record(self.root,self.key,{**self.state,'id':'older-attempt','user_action':'confirm'})
  record(self.root,self.key,self.state)
  flow=report(self.root,self.key)['attempt_flow'];self.assertEqual(flow['user_actions'],[]);self.assertEqual(flow['milestones'],{})
 def test_stopped_capture_reports_what_it_was_waiting_for(self):
  record(self.root,self.key,self.state)
  state={**self.state,'phase':'error','error_code':'capture_no_oauth'}
  record(self.root,self.key,state);atomic_json(self.directory/'state.json',state)
  self.assertEqual(report(self.root,self.key)['attempt_flow']['wait_target'],'oauth_request_and_saved_configuration')

 def test_full_history_with_complete_evidence_does_not_reset_at_json_limit(self):
  self.state.update(checks={name:True for name in ('device','tls','private_config','public_config','transport_test','native_response')},diagnostic_baseline={'started':0,'s3_tls_accepted':0,'audio_requests':0,'response_submitted':0})
  atomic_json(self.helper,{'ready':True,'capture_saved':True,'registration_upstream_requests':4294967295,'baseconfig_upstream_requests':4294967295,'last_error_type':'ConnectionRefusedError','last_upstream_status':503})
  for index in range(MAX_EVENTS):
   atomic_json(self.project/'runtime/device_tests'/(self.key+'.json'),{'started':time.time(),'s3_tls_accepted':4294967000+index,'audio_requests':4294967000+index,'response_submitted':4294967000+index})
   record(self.root,self.key,{**self.state,'updated':time.time(),'phase':'awaiting_confirmation','user_action':'confirm'})
  self.assertEqual(len(json.loads((self.directory/'diagnostic_events.json').read_text())),MAX_EVENTS)
  self.assertEqual(len(report(self.root,self.key)['timeline']),MAX_EVENTS)

 def test_unknown_public_google_host_is_preserved_in_tls_evidence(self):
  self.log(['[speaker-transport] host=www.google.com tls_reason=TLSV1_ALERT_UNKNOWN_CA','[speaker-transport] host=private-device.local tls_reason=TLSV1_ALERT_UNKNOWN_CA'])
  rows=report(self.root,self.key)['transport']['tls_rejections'];self.assertIn('www.google.com',[r['host'] for r in rows]);self.assertNotIn('private-device.local',json.dumps(rows))
 def test_openssl_patch_version_is_not_truncated(self):
  with patch('ssl.OPENSSL_VERSION','OpenSSL 3.0.17 1 Jul 2025'):value=report(self.root,self.key)
  self.assertEqual(value['software']['openssl'],'3.0.17');self.assertEqual(value['installation']['firewall_backend'],'nftables');self.assertIn('nft',value['installation']['tools_available'])

 def test_handshake_metadata_is_sanitized_and_included_in_report(self):
  from tls_client_hello import HandshakeObserver,remember
  from test_tls_client_hello import hello
  observer=HandshakeObserver();observer.message('read',22,1,hello());observer.message('read',21,48,b'\x02\x30')
  sample=observer.finish('tls_error','TLSV1_ALERT_UNKNOWN_CA')
  worker={'tls_client_hello_observer_enabled':True,'tls_handshake_samples':remember([],sample)}
  worker['tls_handshake_samples'][0]['private_field']='private handshake secret'
  atomic_json(self.project/'runtime/device_tests'/(self.key+'.json'),worker)
  value=report(self.root,self.key);text=json.dumps(value)
  self.assertTrue(value['tls_evidence']['peer_offered_protocols_measured']);self.assertEqual(value['tls_evidence']['client_handshakes']['samples'][0]['assessment']['category'],'peer_reported_unknown_ca');self.assertNotIn('private handshake secret',text)
 def test_older_worker_does_not_claim_clienthello_measurements(self):
  value=report(self.root,self.key);self.assertFalse(value['tls_evidence']['peer_offered_protocols_measured']);self.assertEqual(value['tls_evidence']['client_handshakes']['samples'],[])

 def test_largest_bounded_hello_groups_remain_readable(self):
  from tls_client_hello import remember,MAX_SAMPLES
  now=time.time();samples=[]
  for index in range(MAX_SAMPLES):
   value={'client_hello':{'status':'captured','sni':f'host{index}.googleapis.com','sni_present':True,'legacy_version':'0x0303','offered_versions':[f'0x{v:04x}' for v in range(128)],'cipher_suites':[f'0x{v:04x}' for v in range(128)],'signature_algorithms':[f'0x{v:04x}' for v in range(64)],'supported_groups':[f'0x{v:04x}' for v in range(64)],'alpn':['h2']*16},'outcome':'accepted'}
   samples=remember(samples,value,now)
  path=self.project/'runtime/device_tests'/(self.key+'.json');atomic_json(path,{'tls_handshake_samples':samples,'tls_client_hello_observer_enabled':True,'tls_accepted':42})
  self.assertLess(path.stat().st_size,262144)
  value=report(self.root,self.key);self.assertEqual(value['transport']['worker_totals']['tls_accepted'],42);self.assertEqual(len(value['tls_evidence']['client_handshakes']['samples']),MAX_SAMPLES)

 def test_cast_date_release_format_is_preserved_without_arbitrary_text(self):
  for cast,expected in (('20260403_1026_RC35','20260403_1026_RC35'),('3.78.540761','3.78.540761'),('private firmware secret',None),('20260403_1026_RC35 private token',None)):
   atomic_json(self.root/'panel_devices.json',{'devices':[{'id':self.ident,'firmware':{'cast_version':cast}}]})
   self.assertEqual(report(self.root,self.key)['speaker']['firmware']['cast_version'],expected)
 def test_worker_command_failure_type_is_not_lost_or_raw_details_exported(self):
  atomic_json(self.project/'runtime/device_tests'/(self.key+'.json'),{'state':'failed','error_type':'CalledProcessError','error':'private command and path'})
  value=report(self.root,self.key);self.assertEqual(value['installation']['worker_last_error_type'],'CalledProcessError');self.assertNotIn('private command and path',json.dumps(value))
