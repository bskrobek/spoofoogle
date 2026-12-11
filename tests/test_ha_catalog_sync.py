import json,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
import ha_catalog_sync as sync
import ha_entity_catalog as catalog
from local_command_catalog import catalog as command_catalog

class SyncTests(unittest.TestCase):
    def test_commands_are_only_polish_and_english_and_exact(self):
        commands={code:command_catalog(code)['phrases']['ha_sync'] for code in ('pl','en')}
        with patch.object(sync,'request_sync',return_value={'state':'ready'}) as request,patch.object(sync,'message',side_effect=lambda root,text:text):
            from local_voice_commands import profile
            for code,phrases in commands.items():
                with patch.object(sync,'command_profile',return_value=profile({'whisper_language':code})):
                    for phrase in phrases:self.assertIn('Odświeżyłam',sync.handle(phrase,Path('/unused')))
            self.assertEqual(request.call_count,sum(map(len,commands.values())))
            self.assertIsNone(sync.handle('turn on sync devices lamp',Path('/unused')))
            self.assertIsNone(sync.handle('wyłącz urządzenia',Path('/unused')))

    def test_status_commands_do_not_start_a_job(self):
        with patch.object(sync,'status',return_value={'state':'idle'}),patch.object(sync,'request_sync') as request,patch.object(sync,'message',side_effect=lambda root,text:text):
            from local_voice_commands import profile
            for code in ('pl','en'):
                phrases=command_catalog(code)['phrases']['ha_sync_status']
                with patch.object(sync,'command_profile',return_value=profile({'whisper_language':code})):
                    for phrase in phrases:self.assertIn('Nie uruchomiono',sync.handle(phrase,Path('/unused')))
            request.assert_not_called()

    def test_background_job_is_shared_deduplicated_and_has_a_cooldown(self):
        entered=threading.Event();release=threading.Event()
        def refresh(**kwargs):
            entered.set();release.wait(3);return {'count':3}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'app';root.mkdir()
            with patch.object(catalog,'refresh',side_effect=refresh) as work:
                started=time.monotonic()
                first=sync.request_sync(root,wait=0)
                self.assertLess(time.monotonic()-started,.5)
                self.assertTrue(entered.wait(1))
                self.assertEqual(first['state'],'running')
                self.assertEqual(sync.request_sync(root,wait=0)['state'],'running')
                self.assertEqual(work.call_count,1)
                release.set()
                for _ in range(100):
                    if sync.status(root)['state']!='running':break
                    time.sleep(.01)
                self.assertEqual(sync.status(root)['state'],'ready')
                self.assertEqual(sync.request_sync(root)['state'],'recent')
                self.assertEqual(work.call_count,1)

    def test_failed_sync_reports_error_without_removing_cached_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'app';root.mkdir();cache=root/'ha_entity_catalog.json'
            cache.write_text('{"old":true}')
            with patch.object(catalog,'refresh',side_effect=TimeoutError('private endpoint')):
                value=sync.request_sync(root)
            self.assertEqual(value['state'],'error')
            self.assertEqual(value['error_type'],'TimeoutError')
            self.assertNotIn('private endpoint',json.dumps(value))
            self.assertEqual(cache.read_text(),'{"old":true}')

    def test_worker_resolves_status_to_shared_configuration_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'app';root.mkdir()
            (root/'assistant_backend.json').write_text('{}')
            worker=Path(directory)/'worker';worker.mkdir()
            (worker/'assistant_backend.json').symlink_to(root/'assistant_backend.json')
            self.assertEqual(sync._status_path(root),sync._status_path(worker))

    def test_responses_use_polish_or_english_fallback(self):
        text='Odświeżyłam listę urządzeń z Home Assistanta.'
        with patch.object(sync,'selected',return_value='pl'):
            self.assertEqual(sync.message(Path('/unused'),text),text)
        for code in ('en','de','fr','es','it','nl'):
            with patch.object(sync,'selected',return_value=code):
                self.assertEqual(sync.message(Path('/unused'),text),'I refreshed the Home Assistant device list.')
        for phrase in ('synchronisiere die Geräte','synchronise les appareils','sincroniza los dispositivos','sincronizza i dispositivi','synchroniseer de apparaten'):
            with patch.object(sync,'request_sync') as request:
                self.assertIsNone(sync.handle(phrase,Path('/unused')))
                request.assert_not_called()
