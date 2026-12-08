"""Text retention, expiry metadata and per-speaker configuration."""
import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import privacy
from panel_data import diagnostic_transcripts,turns
from speaker_settings import save,settings

class TranscriptRetentionTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  self.policy={'save_transcripts':True,'transcript_until':0,'transcript_retention_minutes':1440}
  self.configure()
 def configure(self):
  (self.root/'privacy.json').write_text(json.dumps(self.policy))
 def test_keeps_text_beyond_one_hour_and_cleans_after_day(self):
  privacy.transcript_diagnostic(self.root,'Synthetic text',now=1000)
  privacy.cleanup(self.root,now=1000+7200)
  log=self.root.parent/'logs/transcript_diagnostics.jsonl'
  self.assertTrue(log.exists())
  with patch('panel_data.time.time',return_value=1000+7200):self.assertEqual(diagnostic_transcripts(self.root)[0]['transcript'],'Synthetic text')
  privacy.cleanup(self.root,now=1000+86400)
  self.assertFalse(log.exists())
 def test_more_than_thirty_entries_survive_until_age_limit(self):
  for i in range(40):privacy.transcript_diagnostic(self.root,'Text '+str(i),now=1000+i)
  log=self.root.parent/'logs/transcript_diagnostics.jsonl'
  self.assertEqual(len(log.read_text().splitlines()),40)
 def test_size_and_count_safety_caps_still_apply(self):
  with patch.object(privacy,'TRANSCRIPT_ENTRIES',3),patch.object(privacy,'TRANSCRIPT_BYTES',600):
   for i in range(10):privacy.transcript_diagnostic(self.root,str(i)+'x'*90,now=1000+i)
  log=self.root.parent/'logs/transcript_diagnostics.jsonl'
  self.assertLessEqual(len(log.read_text().splitlines()),3);self.assertLessEqual(log.stat().st_size,600)
  self.assertTrue(json.loads(log.read_text().splitlines()[-1])['transcript'].startswith('9'))
 def test_expiry_metadata_has_no_plaintext_and_panel_labels_expired(self):
  now=time.time()
  privacy.transcript_diagnostic(self.root,'Synthetic private text',now=now)
  privacy.metric(self.root,'native',{'started':now-1,'elapsed_seconds':1,'stream':3,'delivery':'submitted','times_seconds':{'whisper':1}})
  log=self.root.parent/'logs/native_turns.jsonl';raw=log.read_text();r=json.loads(raw)
  self.assertNotIn('Synthetic private text',raw)
  self.assertEqual(r['transcript_saved_at'],now)
  self.assertEqual(r['transcript_expires_at'],now+86400)
  self.assertEqual(turns(self.root)[0]['transcript_status'],'available')
  privacy.cleanup(self.root,now=now+86401)
  with patch('panel_data.time.time',return_value=now+86401):self.assertEqual(turns(self.root)[0]['transcript_status'],'expired')
 def test_metadata_does_not_bleed_into_next_silent_turn(self):
  now=time.time();privacy.transcript_diagnostic(self.root,'Synthetic',now=now-5)
  privacy.metric(self.root,'native',{'started':now,'stream':3,'delivery':'quiet_end'})
  r=json.loads((self.root.parent/'logs/native_turns.jsonl').read_text())
  self.assertNotIn('transcript_saved_at',r)
 def test_shared_retention_round_trips_and_primary_can_override(self):
  value=save(self.root,'all',{'diagnostics_enabled':True,'transcript_retention_minutes':1440})
  self.assertEqual(value['transcript_retention_minutes'],1440);self.assertEqual(value['diagnostics_until'],0)
  self.assertEqual(settings(self.root,'primary')['transcript_retention_minutes'],1440)
  save(self.root,'primary',{'transcript_retention_minutes':10080})
  self.assertEqual(settings(self.root,'primary')['transcript_retention_minutes'],10080)
  self.assertEqual(settings(self.root,'all')['transcript_retention_minutes'],1440)
 def test_invalid_retention_does_not_change_config(self):
  save(self.root,'all',{'transcript_retention_minutes':1440})
  for value in (True,0,-1,43201,'1440',1.5):
   with self.assertRaises(ValueError):save(self.root,'all',{'transcript_retention_minutes':value})
  self.assertEqual(settings(self.root,'all')['transcript_retention_minutes'],1440)
 def test_disabled_logging_removes_text_and_reports_disabled(self):
  now=time.time();privacy.transcript_diagnostic(self.root,'Synthetic',now=now)
  self.policy['save_transcripts']=False;self.configure();privacy.cleanup(self.root)
  privacy.metric(self.root,'native',{'started':now+1,'delivery':'submitted','times_seconds':{'whisper':1}})
  self.assertFalse((self.root.parent/'logs/transcript_diagnostics.jsonl').exists())
  self.assertEqual(turns(self.root)[0]['transcript_status'],'disabled')

if __name__=='__main__':unittest.main()
