import unittest
from pathlib import Path
from check_ui_backend_i18n import check,required_messages

class SpeakerStatusTranslationTests(unittest.TestCase):
 def test_all_backend_speaker_labels_and_health_messages_have_english(self):
  root=Path(__file__).resolve().parents[1]
  required=required_messages(root)
  self.assertGreaterEqual(len(required),20)
  self.assertEqual(check(root)['missing'],[])
 def test_dynamic_tls_diagnostics_cover_both_client_paths(self):
  required=required_messages(Path(__file__).resolve().parents[1])
  for prefix in ('Połączenie głosowe','Usługa pomocnicza'):
   self.assertTrue(any(message.startswith(prefix+' {0}:') for message in required))
