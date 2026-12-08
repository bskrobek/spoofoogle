import json
from pathlib import Path
import tempfile
import time
import unittest
import privacy


class PrivacyTests(unittest.TestCase):
    def test_default_never_writes_recordings_or_conversation_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            privacy.save_recording(root,1,1,b'private-audio',b'private-request')
            self.assertFalse((root/'runtime'/'recordings').exists())
            privacy.metric(root,'native',{'question':'private-question','answer':'private-answer',
                'error':'private-error','elapsed_seconds':1.2,'delivery':'submitted'})
            recorded=(root/'logs'/'native_turns.jsonl').read_text()
            self.assertNotIn('private-',recorded)
            self.assertEqual(json.loads(recorded)['elapsed_seconds'],1.2)

    def test_opt_in_capture_has_retention_and_legacy_cleanup_is_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'project'
            root.mkdir()
            outside=Path(directory)/'outside.wav'
            outside.write_bytes(b'keep')
            (root/'privacy.json').write_text('{"save_recordings":true,"recording_retention_minutes":1}')
            privacy.save_recording(root,1,1,b'audio',b'request')
            captures=root/'runtime'/'recordings'
            self.assertEqual(len(list(captures.iterdir())),2)
            privacy.cleanup(root,now=time.time()+61)
            self.assertFalse(list(captures.iterdir()))
            (root/'native_capture_old.bin').write_bytes(b'old')
            assets=root/'assets'
            assets.mkdir()
            (assets/'mic_flac_header.bin').write_bytes(b'fLaC')
            privacy.cleanup(root)
            self.assertFalse((root/'native_capture_old.bin').exists())
            self.assertTrue((assets/'mic_flac_header.bin').exists())
            self.assertTrue(outside.exists())
            (root/'privacy.json').write_text('{"diagnostic_capture":true,"recording_retention_minutes":1}')
            debug=root/'s3_control_debug'
            debug.mkdir()
            (debug/'synthetic.bin').write_bytes(b'private-debug')
            privacy.cleanup(root,now=time.time()+61)
            self.assertFalse(list(debug.iterdir()))

    def test_nonboolean_settings_cannot_enable_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'privacy.json').write_text('{"save_recordings":"false","diagnostic_capture":1}')
            self.assertFalse(privacy.settings(root)['save_recordings'])
            self.assertFalse(privacy.settings(root)['diagnostic_capture'])

    def test_transcripts_are_opt_in_expire_and_do_not_store_replies(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            log=root/'logs'/'transcript_diagnostics.jsonl'
            privacy.transcript_diagnostic(root,'synthetic command',now=1000)
            self.assertFalse(log.exists())
            config={'save_transcripts':True,'transcript_until':2000,'transcript_retention_minutes':1}
            (root/'privacy.json').write_text(json.dumps(config))
            privacy.transcript_diagnostic(root,'synthetic command',{'route':'fallback',
                'error_code':'no_valid_targets','answer':'private-reply','token':'secret'},now=1000)
            row=json.loads(log.read_text())
            self.assertEqual(row['transcript'],'synthetic command')
            self.assertEqual(row['route'],'fallback')
            self.assertNotIn('private-reply',log.read_text())
            self.assertNotIn('secret',log.read_text())
            privacy.cleanup(root,now=1061)
            self.assertFalse(log.exists())
            privacy.transcript_diagnostic(root,'other synthetic command',now=1100)
            pending=log.with_suffix('.pending')
            pending.write_text('interrupted synthetic write')
            privacy.cleanup(root,now=2001)
            self.assertFalse(log.exists())
            self.assertFalse(pending.exists())

    def test_transcripts_are_bounded_and_disabled_strictly(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            config={'save_transcripts':True,'transcript_until':2000}
            (root/'privacy.json').write_text(json.dumps(config))
            for i in range(40):
                privacy.transcript_diagnostic(root,'synthetic command '+str(i)+'x'*3000,now=1000+i)
            log=root/'logs'/'transcript_diagnostics.jsonl'
            rows=[json.loads(line) for line in log.read_text().splitlines()]
            self.assertLessEqual(len(rows),privacy.TRANSCRIPT_ENTRIES)
            self.assertLessEqual(log.stat().st_size,privacy.TRANSCRIPT_BYTES)
            self.assertLessEqual(len(rows[-1]['transcript']),2000)
            config['save_transcripts']='true'
            (root/'privacy.json').write_text(json.dumps(config))
            privacy.transcript_diagnostic(root,'not enabled',now=1100)
            self.assertFalse(log.exists())
