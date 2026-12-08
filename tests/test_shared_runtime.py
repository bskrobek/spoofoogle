import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from panel_data import atomic_json

NETWORK={'interface':'eth0','local_ip':'192.168.10.2','subnet':'192.168.10.0/24','router_ip':'192.168.10.1','router_mac':'02:00:00:00:00:01','mini_ip':'192.168.10.10','mini_mac':'02:00:00:00:00:10'}

class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'app';self.root.mkdir()
        atomic_json(self.root/'linux_network.json',NETWORK);atomic_json(self.root/'deployment.json',{'legacy_primary':True})
    def payload(self,**change):
        from deployment_settings import state
        config={k:v for k,v in NETWORK.items() if not k.startswith('mini_')};config.update(change)
        return {'configuration':config,'expected_revision':state(self.root)['revision']}
    def test_noop_while_active_never_writes_or_revalidates_host(self):
        import deployment_settings as env
        data=self.payload()
        with patch.object(env,'atomic_json',side_effect=AssertionError('No write')),patch.object(env,'verify_host',side_effect=AssertionError('No host operation')),patch('device_onboarding.manager_ready',return_value=True),patch('device_onboarding.profiles',return_value={'x':{'state':'active'}}):
            self.assertFalse(env.save(data,self.root)['changed'])
    def test_panel_hostnames_can_change_while_active(self):
        from deployment_settings import save
        with patch('device_onboarding.manager_ready',return_value=True),patch('device_onboarding.profiles',return_value={'x':{'state':'active'}}):
            result=save(self.payload(panel_hosts=['spoofoogle.local']),self.root)
        self.assertTrue(result['changed']);self.assertEqual(result['configuration']['mini_ip'],NETWORK['mini_ip'])
    def test_active_network_change_still_blocked(self):
        from deployment_settings import save
        with patch('device_onboarding.manager_ready',return_value=True),patch('device_onboarding.profiles',return_value={'x':{'state':'active'}}):
            with self.assertRaises(ValueError):save(self.payload(router_ip='192.168.10.3'),self.root)
    def test_stale_revision_rejected(self):
        from deployment_settings import save
        data=self.payload();data['expected_revision']='stale'
        with self.assertRaises(ValueError):save(data,self.root)

class SharedRuntimeTests(unittest.TestCase):
    def test_generations_select_distinct_transport_profiles(self):
        from speaker_transport_profiles import for_model
        self.assertEqual(for_model('Google Home Mini').generation,1)
        self.assertEqual(for_model('Google Nest Mini').generation,2)
        self.assertNotEqual(for_model('Google Home Mini').name,for_model('Google Nest Mini').name)
        with self.assertRaises(ValueError):for_model('Unsupported')
    def test_twenty_managed_speakers_have_no_implicit_count_limit(self):
        from device_manager import Supervisor
        from device_onboarding import key_for,profile_path
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'app';root.mkdir();supervisor=Supervisor(root)
            network={k:v for k,v in NETWORK.items() if not k.startswith('mini_')}
            with patch('network_environment.load',return_value=network),patch('device_manager.neighbor',return_value='02:00:00:00:00:20'),patch('device_agent_environment.binding_for',return_value={}),patch('device_manager.subprocess.Popen',return_value=Mock()):
                for i in range(20):
                    ident='device-'+str(i);key=key_for(ident)
                    atomic_json(profile_path(root,key),{'id':ident,'ip':'192.168.10.'+str(30+i),'mac':'02:00:00:00:00:20','model':'Google Home Mini' if i%2 else 'Google Nest Mini','state':'queued','checked_at':time.time()})
                    supervisor.start(key,'agent')
            self.assertEqual(len(supervisor.workers),20)
            self.assertIsNone(supervisor.max_workers)
    def test_bootstrap_identity_never_crosses_devices(self):
        from device_bootstrap_profile import load
        from device_onboarding import key_for
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'app';root.mkdir();profile={'id':'one','mac':'02:00:00:00:00:20','model':'Google Home Mini'}
            directory=root.parent/'runtime/device_bootstrap'/key_for('one');directory.mkdir(parents=True)
            atomic_json(directory/'identity.json',{**profile,'mac':'02:00:00:00:00:21'})
            with self.assertRaises(ValueError):load(profile,root)
            self.assertIsNone(load({**profile,'id':'two'},root).match_response('host','path',b''))

class PrimaryMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)/'app';self.root.mkdir();root=self.root
        self.ident='12345678-1234-1234-1234-123456789abc'
        primary={'name':'First speaker','room':'office','ip_address':NETWORK['mini_ip'],'cast_entity_id':'media_player.first','music_assistant_entity_id':'media_player.first_ma','music_assistant_config_entry_id':'ma-entry'}
        for name,value in [('linux_network.json',NETWORK),('deployment.json',{'legacy_primary':True}),('voice_device.json',primary),('ha_local_assist.json',{'enabled':True}),('speech_preferences.json',{}),('agent_preferences.json',{}),('agent_context.json',{'shared':'house facts','speaker':''}),('privacy.json',{})]:atomic_json(root/name,value)
        atomic_json(root.parent/'runtime/speaker_primary.json',{'voice_device':primary,'ha_policy':{'enabled':True}})
        atomic_json(root.parent/'runtime/speaker_preferences/primary.json',{'context':{'speaker':'speaker facts'},'agent':{'reasoning_effort':'medium'}})
        log=root.parent/'logs/native_turns.jsonl';log.parent.mkdir();log.write_text(json.dumps({'transport':'native_s3','delivery':'submitted','terminal_submitted':True,'recorded_utc_seconds':time.time()})+'\n')
        from mini_timers import Store
        self.timer=Store(root).add(90,'Existing',backend='native')
        self.client=Mock();self.client.rpc.return_value={'structuredContent':{'device':{'id':'a'*32,'model':'Google Home Mini','area_id':'office','identifiers':[['cast',self.ident]],'entities':[{'platform':'cast','entity_id':'media_player.first'}]}}}
    def test_migration_preserves_scope_timer_ids_and_can_roll_back(self):
        from primary_runtime_migration import prepare,commit,rollback
        from speaker_registry import canonical_id
        from mini_timers import Store
        from speaker_settings import settings
        plan=prepare(self.root,self.client);key=commit(plan)
        self.assertEqual(canonical_id('primary',self.root),key)
        new=self.root.parent/f'runtime/device_agents/{key}/app'
        self.assertEqual(Store(new).active()[0]['id'],self.timer)
        effective=settings(self.root,key)
        self.assertEqual(effective['agent']['reasoning_effort'],'medium')
        self.assertEqual(effective['context']['speaker'],'speaker facts')
        self.assertEqual(json.loads((self.root.parent/f'runtime/speaker_configs/{key}/app/voice_device.json').read_text())['cast_entity_id'],'media_player.first')
        self.assertNotIn('mini_ip',json.loads((self.root/'linux_network.json').read_text()))
        rollback(plan)
        self.assertEqual(json.loads((self.root/'linux_network.json').read_text()),NETWORK)
        self.assertEqual(canonical_id('primary',self.root),'primary')
        self.assertEqual(Store(self.root).active()[0]['id'],self.timer)
    def test_changed_configuration_prevents_commit(self):
        from primary_runtime_migration import prepare,commit
        plan=prepare(self.root,self.client)
        atomic_json(self.root/'deployment.json',{'legacy_primary':True,'changed':True})
        with self.assertRaises(ValueError):commit(plan)

class MigrationOwnerTests(unittest.TestCase):
    def test_owner_config_ignores_root_home_under_sudo(self):
        from primary_runtime_migration import owner_mcp_config
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'app';root.mkdir()
            with patch('pwd.getpwuid',return_value=Mock(pw_dir='/home/project-owner')) as lookup,patch.dict('os.environ',{'HOME':'/root','SUDO_USER':'unrelated'}):
                self.assertEqual(owner_mcp_config(root),Path('/home/project-owner/.codex/config.toml'))
                lookup.assert_called_once_with(root.parent.stat().st_uid)

    def test_client_uses_explicit_owner_config(self):
        from ha_entity_catalog import Client
        with tempfile.TemporaryDirectory() as folder:
            config=Path(folder)/'config.toml'
            config.write_text('[mcp_servers.home-assistant]\nurl="http://127.0.0.1:1234/mcp"\n')
            with patch.object(Client,'rpc',return_value={}),patch('ha_entity_catalog.Path.home',side_effect=AssertionError('Must not read root HOME')):
                client=Client(timeout=4,config_path=config)
            self.assertEqual(client.url,'http://127.0.0.1:1234/mcp')
