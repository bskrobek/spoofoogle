import http.client,json,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch,Mock
from panel_server import PanelServer,password_record
from panel_data import snapshot,save_settings,turns,atomic_json
from agent_preferences import load as preferences

class PanelTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'app';self.root.mkdir()
        (self.root/'voice_device.json').write_text(json.dumps({'name':'Mini','room':'gabinet','ip_address':'192.168.50.53','private':'DO_NOT_RETURN'}))
        (self.root/'ha_local_assist.json').write_text(json.dumps({'enabled':True,'agent_id':'conversation.home_assistant','device_id':'a'*32}))
        (self.root/'privacy.json').write_text('{"save_recordings":false}')
        (self.root/'linux_network.json').write_text(json.dumps({'mini_ip':'192.168.50.53','mini_mac':'aa:bb:cc:dd:ee:10','interface':'test0','local_ip':'192.168.50.56','subnet':'192.168.50.0/24','router_ip':'192.168.50.1','router_mac':'aa:bb:cc:dd:ee:02'}))
        self.auth=Path(self.temp.name)/'auth.json';self.auth.write_text(json.dumps(password_record('synthetic-test-password')))
        self.server=PanelServer(('127.0.0.1',0),self.root,self.auth)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
    def stop(self):self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)
    def request(self,method,path,data=None,headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        body=json.dumps(data) if data is not None else None
        connection.request(method,path,body=body,headers=headers or {})
        response=connection.getresponse();raw=response.read();header=dict(response.getheaders());status=response.status
        connection.close()
        return status,header,raw
    def login(self):
        status,header,raw=self.request('POST','/api/login',{'password':'synthetic-test-password'},{'X-Mini-Panel':'1'})
        self.assertEqual(status,200)
        return {'X-Mini-Panel':'1','Cookie':header['Set-Cookie'].split(';')[0]}
    def test_instruction_payload_above_old_limit_is_accepted_only_on_settings(self):
        headers=self.login();text='Synthetic instruction. '*500
        with patch('speaker_settings.save',return_value={'context':{'instruction_overrides':{'pl':text}}}) as save:
            status,_,_=self.request('POST','/api/settings',{'speaker_id':'all','context':{'instruction_overrides':{'pl':text}}},headers)
        self.assertEqual(status,200);save.assert_called_once()
        self.assertEqual(self.request('POST','/api/login',{'password':'x'*9000},{'X-Mini-Panel':'1'})[0],413)

    def test_login_is_required_and_secrets_never_appear_in_snapshot(self):
        self.assertEqual(self.request('GET','/api/state')[0],401)
        headers=self.login()
        with patch('panel_data.services',return_value={n:{'memory_bytes':0,'state':'active'} for n in ('mini-voice.service','mini-network.service','mini-panel.service')}):
            status,_,raw=self.request('GET','/api/state',headers=headers)
        self.assertEqual(status,200);self.assertNotIn(b'DO_NOT_RETURN',raw);self.assertNotIn(b'device_id',raw)
        self.assertNotIn(b'auth.json',raw)
        self.request('POST','/api/logout',{},headers)
        self.assertEqual(self.request('GET','/api/state',headers=headers)[0],401)
    def test_onboarding_actions_require_login_and_strict_payload(self):
        data={'action':'check','id':'synthetic-office'}
        self.assertEqual(self.request('POST','/api/devices/onboarding',data,{'X-Mini-Panel':'1'})[0],401)
        headers=self.login()
        self.assertEqual(self.request('POST','/api/devices/onboarding',{**data,'command':'unexpected'},headers)[0],400)
        with patch('device_onboarding.preflight',return_value={'state':'checked'}) as preflight:
            status,_,_=self.request('POST','/api/devices/onboarding',data,headers)
        self.assertEqual(status,200);preflight.assert_called_once_with('synthetic-office',self.root)

    def test_active_speaker_count_tracks_voice_connections_not_processes(self):
        from speaker_panel import snapshot as selected_snapshot
        items=[{'speaker_id':'primary','name':'Mini','status':'active','health':{'voice_connected':False}},
               {'speaker_id':'a'*16,'name':'Other','status':'active','health':{'voice_connected':True,'state':'ready'}}]
        with patch('speaker_panel.speakers',return_value=items):
            value=selected_snapshot(self.root)
        self.assertEqual(value['stats']['active_speakers'],1)

    def test_cross_origin_and_rebinding_are_rejected(self):
        self.assertEqual(self.request('POST','/api/login',{'password':'synthetic-test-password'})[0],403)
        self.assertEqual(self.request('POST','/api/login',{'password':'synthetic-test-password'},
            {'X-Mini-Panel':'1','Origin':'http://evil.example'})[0],403)
        self.assertEqual(self.request('GET','/api/session',headers={'Host':'evil.example'})[0],403)
        self.assertEqual(self.request('GET','/../auth.json')[0],404)
    def test_branding_image_is_available_before_login_without_exposing_other_files(self):
        status,headers,raw=self.request('GET','/logo-mark.png')
        self.assertEqual(status,200)
        self.assertEqual(headers['Content-Type'],'image/png')
        self.assertTrue(raw.startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertEqual(self.request('GET','/panel/logo-mark.png')[0],404)
        self.assertEqual(self.request('GET','/api/state')[0],401)
    def test_settings_validate_and_preserve_unrelated_device_configuration(self):
        headers=self.login()
        status,_,_=self.request('POST','/api/settings',{'name':'Nowe Mini','room':'gabinet',
            'agent':{'reasoning_effort':'high','reply_style':'normal'}},headers)
        self.assertEqual(status,200)
        self.assertEqual(json.loads((self.root/'voice_device.json').read_text())['private'],'DO_NOT_RETURN')
        self.assertEqual(preferences(self.root)['reasoning_effort'],'high')
        self.assertEqual(self.request('POST','/api/settings',{'command':'unexpected'},headers)[0],400)
        self.assertEqual(self.request('POST','/api/settings',{'local_first':'false'},headers)[0],400)
        self.assertEqual(json.loads((self.root/'ha_local_assist.json').read_text())['enabled'],True)
    def test_diagnostic_expiry_and_disable_are_enforced(self):
        save_settings({'diagnostics_enabled':True},self.root)
        policy=json.loads((self.root/'privacy.json').read_text())
        self.assertTrue(1700<policy['transcript_until']-time.time()<=1800)
        self.assertFalse(policy['save_recordings'])
        log=self.root.parent/'logs/transcript_diagnostics.jsonl';log.write_text('{"transcript":"synthetic"}')
        save_settings({'diagnostics_enabled':False},self.root)
        self.assertFalse(log.exists())
    def test_capture_and_route_are_correlated_with_the_correct_turn(self):
        logs=self.root.parent/'logs';logs.mkdir()
        started=time.time();stamp=__import__('datetime').datetime.fromtimestamp(started).strftime('%Y-%m-%d %H:%M:%S,%f')[:-3]
        (logs/'assistant.log').write_text(stamp+' handler [s3-timing] capture stream=1 elapsed_seconds=3.2\n')
        (logs/'local_ha_turns.jsonl').write_text(json.dumps({'recorded_utc_seconds':started+1,'route':'handled'})+'\n')
        (logs/'native_turns.jsonl').write_text(json.dumps({'started':started,'recorded_utc_seconds':started+2,
            'stream':1,'elapsed_seconds':2,'delivery':'submitted','times_seconds':{'whisper':1.5,'sapi':.3}})+'\n')
        row=turns(self.root)[0]
        self.assertEqual(row['route'],'local');self.assertEqual(row['capture'],3.2);self.assertEqual(row['total'],5.2)
        self.assertNotIn('transcript',row)
    def test_discovery_only_registers_minis_in_the_local_network(self):
        import panel_discovery,sys
        infos={
            'mini':Mock(properties={b'md':b'Google Home Mini',b'fn':b'Mini',b'id':b'one'},addresses=[bytes([192,168,50,53])],port=8009),
            'tv':Mock(properties={b'md':b'Chromecast',b'fn':b'TV'},addresses=[bytes([192,168,50,60])],port=8009),
            'remote':Mock(properties={b'md':b'Google Nest Mini'},addresses=[bytes([8,8,8,8])],port=8009)}
        zc=Mock();zc.get_service_info.side_effect=lambda kind,name,timeout:infos[name]
        def browser(zc,kind,listener):
            for name in infos:listener.add_service(zc,kind,name)
            return Mock()
        module=Mock(Zeroconf=Mock(return_value=zc),ServiceBrowser=browser,ServiceListener=object,IPVersion=Mock())
        with patch.dict(sys.modules,{'zeroconf':module}),patch.object(panel_discovery,'_LAST',0),patch.object(panel_discovery.time,'sleep'),patch('speaker_firmware.read',return_value={'cast_version':'3.78.synthetic','build_number':'123456','checked_at':1,'status':'ok'}) as firmware:
            self.assertEqual(panel_discovery.scan(self.root),1)
        discovered=json.loads((self.root/'panel_devices.json').read_text())['devices']
        self.assertEqual(discovered[0]['ip'],'192.168.50.53')
        firmware.assert_called_once_with('192.168.50.53')
        self.assertEqual(discovered[0]['firmware']['cast_version'],'3.78.synthetic')
        self.assertEqual(len(discovered),1)

    def test_successful_ai_fallback_is_not_reported_as_an_execution_error(self):
        logs=self.root.parent/'logs';logs.mkdir()
        started=time.time()
        (logs/'local_ha_turns.jsonl').write_text(json.dumps({'recorded_utc_seconds':started+1,
            'route':'fallback','error_code':'no_intent_match'})+'\n')
        (logs/'native_turns.jsonl').write_text(json.dumps({'started':started,'recorded_utc_seconds':started+2,
            'stream':1,'elapsed_seconds':2,'delivery':'submitted','times_seconds':{'whisper':1.5,'sapi':.3}})+'\n')
        row=turns(self.root)[0]
        self.assertEqual(row['route'],'ai');self.assertIsNone(row['ha_error'])
        self.assertEqual(row['ha_fallback_reason'],'no_intent_match')

    def test_event_transcript_requires_active_policy_and_matching_turn(self):
        logs=self.root.parent/'logs';logs.mkdir();now=time.time()
        (self.root/'privacy.json').write_text(json.dumps({'save_transcripts':True,'transcript_until':0,'transcript_retention_minutes':60}))
        (logs/'transcript_diagnostics.jsonl').write_text(json.dumps({'recorded_utc_seconds':now-1,'transcript':'Stop.','route':'conversation_end'})+'\n')
        (logs/'native_turns.jsonl').write_text(json.dumps({'started':now-2,'recorded_utc_seconds':now,'stream':1,'delivery':'quiet_end','quiet_end_reason':'conversation end command'})+'\n'+json.dumps({'started':now+1,'recorded_utc_seconds':now+2,'stream':3,'delivery':'quiet_end','quiet_end_reason':'no speech'})+'\n')
        data=turns(self.root)
        self.assertEqual(data[0]['transcript'],'Stop.');self.assertEqual(data[0]['event'],'conversation_end')
        self.assertEqual(data[1]['event'],'silence');self.assertNotIn('transcript',data[1])
        (self.root/'privacy.json').write_text(json.dumps({'save_transcripts':False}))
        self.assertNotIn('transcript',turns(self.root)[0])
        (self.root/'privacy.json').write_text(json.dumps({'save_transcripts':True,'transcript_until':now-10}))
        self.assertNotIn('transcript',turns(self.root)[0])

    def test_timer_api_requires_login_and_validates_mutations(self):
        self.assertEqual(self.request('POST','/api/timers',{'action':'test'},{'X-Mini-Panel':'1'})[0],401)
        headers=self.login()
        (self.root/'timer_settings.json').write_text('{"enabled":true}')
        status,_,raw=self.request('POST','/api/timers',{'action':'create','seconds':10,'name':'Test'},headers)
        self.assertEqual(status,200);key=json.loads(raw)['id']
        from mini_timers import snapshot as timer_snapshot
        self.assertEqual(timer_snapshot(self.root)[0]['state'],'pending')
        self.assertEqual(self.request('POST','/api/timers',{'action':'create','seconds':True},headers)[0],400)
        self.assertEqual(self.request('POST','/api/timers',{'action':'cancel','id':key},headers)[0],200)
        self.assertEqual(timer_snapshot(self.root)[0]['state'],'cancelled')

    def test_common_speaker_control_requires_auth_and_strict_payload(self):
        data={'speaker_id':'primary','action':'connect'}
        self.assertEqual(self.request('POST','/api/speakers/control',data,{'X-Mini-Panel':'1'})[0],401)
        headers=self.login()
        self.assertEqual(self.request('POST','/api/speakers/control',{**data,'command':'unexpected'},headers)[0],400)
        with patch('speaker_registry.control',return_value={'ok':True}) as control:
            self.assertEqual(self.request('POST','/api/speakers/control',data,headers)[0],200)
        control.assert_called_once_with('primary','connect',self.root)

    def test_selected_state_rejects_unknown_speaker(self):
        headers=self.login()
        self.assertEqual(self.request('GET','/api/state?speaker=unknown',headers=headers)[0],400)

    def test_settings_scope_is_explicit_and_room_cannot_be_guessed(self):
        headers=self.login()
        with patch('speaker_settings.save',return_value={'ok':True}) as save:
            self.assertEqual(self.request('POST','/api/settings',{'speaker_id':'all','agent':{'reply_style':'normal'}},headers)[0],200)
        save.assert_called_once_with(self.root,'all',{'agent':{'reply_style':'normal'}})
        self.assertEqual(self.request('POST','/api/settings',{'speaker_id':'primary','room':'other-room'},headers)[0],400)

    def test_timer_scope_passes_to_owner_router(self):
        headers=self.login();data={'speaker_id':'primary','action':'cancel','id':'synthetic'}
        with patch('speaker_panel.timer_action',return_value={'ok':True}) as action:
            self.assertEqual(self.request('POST','/api/timers',data,headers)[0],200)
        action.assert_called_once_with(data,self.root)


    def test_release_update_actions_require_session_and_fixed_payload(self):
        self.assertEqual(self.request('POST','/api/updates/check',{}, {'X-Mini-Panel':'1'})[0],401)
        headers=self.login()
        with patch('release_updates.check',return_value={'release':{'available':False}}) as check:
            status,_,raw=self.request('POST','/api/updates/check',{'prereleases':True},headers)
        self.assertEqual(status,200);check.assert_called_once_with(self.root.parent,True)
        self.assertEqual(self.request('POST','/api/updates/install',{},headers)[0],409)
        self.assertEqual(self.request('POST','/api/updates/check',{'prereleases':'yes'},headers)[0],409)

    def test_loopback_health_has_no_user_data(self):
        status,_,raw=self.request('GET','/api/health')
        self.assertEqual(status,200);self.assertEqual(set(json.loads(raw)),{'version','ready'})

    def test_updater_blocks_configuration_writes_but_preserves_session_access(self):
        headers=self.login()
        with patch('release_updates.public_state',return_value={'busy':True}),patch('speaker_settings.save') as save:
            status,_,raw=self.request('POST','/api/settings',{'speaker_id':'all','agent':{'reply_style':'normal'}},headers)
            self.assertEqual(status,409);self.assertEqual(json.loads(raw)['code'],'update_busy')
            save.assert_not_called()
            self.assertEqual(self.request('GET','/api/session',headers=headers)[0],200)
            self.assertEqual(self.request('POST','/api/logout',{},headers)[0],200)

    def test_setup_report_requires_login_and_never_exports_auth_or_identity(self):
        from device_onboarding import key_for
        key=key_for('synthetic-report-device');endpoint='/api/speakers/setup/diagnostics?speaker_id='+key
        with patch('speaker_setup_diagnostics.report') as build:
            self.assertEqual(self.request('GET',endpoint)[0],401)
        build.assert_not_called()
        atomic_json(self.root.parent/'runtime/device_profiles'/(key+'.json'),{'id':'synthetic-report-device','model':'Google Nest Mini','name':'private speaker label','ip':'192.168.50.33','mac':'02:00:00:00:00:20'})
        headers=self.login();status,response_headers,raw=self.request('GET',endpoint,headers=headers)
        self.assertEqual(status,200);self.assertEqual(response_headers['Cache-Control'],'no-store')
        value=json.loads(raw);self.assertEqual(value['schema_version'],2)
        for private in (b'private speaker label',b'192.168.50.33',b'02:00:00:00:00:20',b'synthetic-report-device',headers['Cookie'].encode()):self.assertNotIn(private,raw)

    def test_setup_report_rejects_invalid_keys_and_sanitizes_internal_errors(self):
        headers=self.login()
        self.assertEqual(self.request('GET','/api/speakers/setup/diagnostics?speaker_id=../private',headers=headers)[0],400)
        with patch('speaker_setup_diagnostics.report',side_effect=OSError('private filesystem token')):
            status,_,raw=self.request('GET','/api/speakers/setup/diagnostics?speaker_id='+'a'*16,headers=headers)
        self.assertEqual(status,500);self.assertNotIn(b'private filesystem token',raw)
