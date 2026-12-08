from datetime import datetime
import json,tempfile,time,unittest
from pathlib import Path
from speaker_health import health_for,HOSTS

class SpeakerHealthTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'app';self.root.mkdir()
        self.key='a'*16;self.item={'speaker_id':self.key,'driver':'managed','status':'active','setup':{'configuration_ready':True,'requirements':{'tls':True,'private_config':True,'public_config':True,'transport_test':True}}}
        self.path=self.root.parent/'runtime/device_tests'/(self.key+'.json');self.path.parent.mkdir(parents=True)
    def report(self,**values):
        values.setdefault('network_health',{'at':time.time(),'table_present':True,'connection_slots':{'voice':1}})
        self.path.write_text(json.dumps(values))
        delivery=self.root.parent/'runtime/device_agents'/self.key/'runtime/voice_delivery.json'
        delivery.parent.mkdir(parents=True,exist_ok=True)
        delivery.write_text(json.dumps({'started':time.time(),'at':time.time(),'submitted':True}))

    def test_tls_only_session_does_not_confirm_working_voice(self):
        self.report()
        delivery=self.root.parent/'runtime/device_agents'/self.key/'runtime/voice_delivery.json'
        delivery.unlink()
        value=health_for(self.item,self.root)
        self.assertTrue(value['voice_connected']);self.assertEqual(value['state'],'awaiting_voice_test')

    def test_reply_from_previous_process_does_not_confirm_current_worker(self):
        self.report(started=time.time()-10)
        delivery=self.root.parent/'runtime/device_agents'/self.key/'runtime/voice_delivery.json'
        delivery.write_text(json.dumps({'started':time.time()-30,'submitted':True}))
        self.assertEqual(health_for(self.item,self.root)['state'],'awaiting_voice_test')

    def test_past_test_does_not_make_disconnected_speaker_active(self):
        self.report(started=time.time()-60,s3_tls_accepted=0,network_health={'at':time.time(),'table_present':True,'connection_slots':{'voice':0}})
        value=health_for(self.item,self.root)
        self.assertEqual(value['state'],'waiting_voice');self.assertFalse(value['voice_connected'])

    def test_lost_session_is_not_kept_active_by_response_counter(self):
        self.report(started=time.time()-60,s3_tls_accepted=2,response_submitted=4,network_health={'at':time.time(),'table_present':True,'connection_slots':{'voice':0}})
        self.assertEqual(health_for(self.item,self.root)['state'],'disconnected')

    def test_live_voice_connection_requires_fresh_worker_and_rules(self):
        for health in ({'at':time.time()-40,'table_present':True,'connection_slots':{'voice':1}},
                       {'at':time.time(),'table_present':False,'connection_slots':{'voice':1}},
                       {'at':time.time(),'table_present':True,'connection_slots':{'voice':'1'}}):
            self.report(network_health=health)
            self.assertFalse(health_for(self.item,self.root)['voice_connected'])

    def test_stopped_process_is_not_active_even_with_fresh_socket_snapshot(self):
        self.report();self.item['status']='ready'
        value=health_for(self.item,self.root)
        self.assertEqual(value['state'],'inactive');self.assertFalse(value['voice_connected'])
    def test_running_process_with_missing_oauth_is_not_ready(self):
        self.item['setup']['requirements']['private_config']=False;self.item['setup']['configuration_ready']=False
        value=health_for(self.item,self.root)
        self.assertEqual(value['state'],'needs_setup');self.assertTrue(value['runtime_active']);self.assertEqual(value['issues'][0]['code'],'device_oauth_missing')
        self.assertEqual(self.item['status'],'active')
    def test_peer_rejection_is_visible_even_when_local_files_are_valid(self):
        self.item['setup']['requirements']['transport_test']=False
        self.report(started=time.time()-60,last_tls_error={'host':'www.googleapis.com','reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()})
        value=health_for(self.item,self.root);self.assertEqual(value['state'],'warning')
        self.assertEqual(value['issues'][0]['code'],'tls_peer_rejected');self.assertNotIn('tls_files_missing',[i['code'] for i in value['issues']])
    def test_voice_tls_rejection_is_an_error_and_unrelated_acceptance_does_not_clear_it(self):
        self.report(last_tls_error={'host':'assistant-s3-pa.googleapis.com','reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()-1},last_tls_accepted={'host':'connectivitycheck.gstatic.com','at':time.time()})
        self.assertEqual(health_for(self.item,self.root)['state'],'error')
    def test_same_host_success_and_old_errors_are_not_presented_as_current_faults(self):
        for extra in ({'last_tls_accepted':{'host':'assistant-s3-pa.googleapis.com','at':time.time()}},{'started':time.time()}):
            self.report(last_tls_error={'host':'assistant-s3-pa.googleapis.com','reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()-10},**extra)
            self.assertEqual(health_for(self.item,self.root)['state'],'ready')
    def test_eof_and_untrusted_report_fields_are_not_certificate_faults(self):
        for host,reason in [('play.googleapis.com','UNEXPECTED_EOF_WHILE_READING'),('PRIVATE.invalid','TLSV1_ALERT_UNKNOWN_CA')]:
            self.report(last_tls_error={'host':host,'reason':reason,'at':time.time(),'token':'PRIVATE'})
            value=health_for(self.item,self.root);self.assertEqual(value['state'],'ready');self.assertNotIn('PRIVATE',json.dumps(value))
    def test_log_keeps_rejection_visible_when_last_report_error_is_a_background_eof(self):
        logs=self.root.parent/'logs';logs.mkdir();stamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S,%f')[:23]
        (logs/('device_transport_'+self.key+'.log')).write_text(stamp+' [speaker:'+self.key+'] [speaker-transport] speaker='+self.key+' host=assistant-s3-pa.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA\n')
        self.report(last_tls_error={'host':'homeplatformmesh-pa.googleapis.com','reason':'UNEXPECTED_EOF_WHILE_READING','at':time.time()})
        self.assertEqual(health_for(self.item,self.root)['issues'][0]['host'],'assistant-s3-pa.googleapis.com')
    def test_same_host_success_in_log_clears_an_older_report_rejection(self):
        logs=self.root.parent/'logs';logs.mkdir();stamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S,%f')[:23]
        (logs/('device_transport_'+self.key+'.log')).write_text(stamp+' [speaker:'+self.key+'] [s3-offline] START connection=123\n')
        self.report(last_tls_error={'host':'assistant-s3-pa.googleapis.com','reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()-10},last_tls_accepted={'host':'connectivitycheck.gstatic.com','at':time.time()})
        self.assertEqual(health_for(self.item,self.root)['state'],'ready')
    def test_unresolved_rejection_does_not_disappear_just_because_time_passes(self):
        self.report(started=time.time()-3600,last_tls_error={'host':'assistant-s3-pa.googleapis.com','reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()-1800})
        self.assertEqual(health_for(self.item,self.root)['state'],'error')

    def test_optional_play_rejection_does_not_change_ready_card(self):
        self.report(started=time.time()-60,s3_tls_accepted=1,response_submitted=2,last_tls_error={'host':'play.googleapis.com','reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()-1})
        value=health_for(self.item,self.root)
        self.assertEqual(value['state'],'ready');self.assertEqual(value['severity'],'green');self.assertEqual(value['issues'],[])

    def test_optional_play_rejection_in_log_remains_in_diagnostics_only(self):
        logs=self.root.parent/'logs';logs.mkdir();stamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S,%f')[:23]
        path=logs/('device_transport_'+self.key+'.log')
        line=stamp+' [speaker:'+self.key+'] [speaker-transport] speaker='+self.key+' host=play.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA\n'
        path.write_text(line)
        self.report(started=time.time()-60)
        self.assertEqual(health_for(self.item,self.root)['issues'],[])
        self.assertEqual(path.read_text(),line)

    def test_play_does_not_hide_voice_rejection_or_missing_setup(self):
        logs=self.root.parent/'logs';logs.mkdir();stamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S,%f')[:23]
        (logs/('device_transport_'+self.key+'.log')).write_text(stamp+' [speaker:'+self.key+'] [speaker-transport] speaker='+self.key+' host=assistant-s3-pa.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA\n')
        self.report(started=time.time()-60,last_tls_error={'host':'play.googleapis.com','reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()})
        value=health_for(self.item,self.root)
        self.assertEqual(value['state'],'error');self.assertEqual(value['issues'][0]['host'],'assistant-s3-pa.googleapis.com')
        self.item['setup']['requirements']['private_config']=False
        self.assertEqual(health_for(self.item,self.root)['state'],'needs_setup')

    def test_auxiliary_rejections_do_not_downgrade_verified_active_voice(self):
        for host in HOSTS-{'assistant-s3-pa.googleapis.com'}:
            with self.subTest(host=host):
                self.report(started=time.time()-60,last_tls_error={'host':host,'reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()-1})
                value=health_for(self.item,self.root)
                self.assertEqual(value['state'],'ready');self.assertEqual(value['issues'],[])

    def test_auxiliary_rejection_still_warns_without_voice_evidence(self):
        self.item['setup']['requirements']['transport_test']=False
        self.report(last_tls_error={'host':'www.googleapis.com','reason':'TLSV1_ALERT_UNKNOWN_CA','at':time.time()-1})
        value=health_for(self.item,self.root)
        self.assertEqual(value['state'],'warning')
        self.assertIn('voice_test_required',[issue['code'] for issue in value['issues']])
        self.assertIn('tls_peer_rejected',[issue['code'] for issue in value['issues']])

    def test_other_auxiliary_rejection_is_retained_in_logs(self):
        logs=self.root.parent/'logs';logs.mkdir();stamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S,%f')[:23]
        path=logs/('device_transport_'+self.key+'.log')
        line=stamp+' [speaker:'+self.key+'] [speaker-transport] speaker='+self.key+' host=www.googleapis.com tls_reason=TLSV1_ALERT_UNKNOWN_CA\n'
        path.write_text(line);self.report(started=time.time()-60)
        self.assertEqual(health_for(self.item,self.root)['state'],'ready');self.assertEqual(path.read_text(),line)
