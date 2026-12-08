import concurrent.futures,json,sqlite3,tempfile,threading,unittest
from pathlib import Path
from utterance_claim import claim,fingerprint,matching
from speaker_arbitration import db_path

class UtteranceClaimTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name);self.app=root/'app';self.app.mkdir()
        (self.app/'linux_network.json').write_text('{}')
        (self.app/'speaker_arbitration.json').write_text('{"mode":"active"}')
        self.devices=[]
        for key in ('1111222233334444','5555666677778888'):
            app=root/'runtime/device_agents'/key/'app';app.mkdir(parents=True)
            (app/'linux_network.json').symlink_to(self.app/'linux_network.json')
            self.devices.append(app)
        self.text='Jaka będzie dzisiaj pogoda w Warszawie'

    def test_followup_and_wake_for_same_question_have_one_owner(self):
        first=claim(self.devices[0],'followup',self.text,100,102,now=103)
        other=claim(self.devices[1],'wake',self.text,100.2,102.2,now=104)
        self.assertEqual(first['action'],'allow');self.assertEqual(other['action'],'suppress')
        self.assertEqual(other['winner'],self.devices[0].parent.name)

    def test_racing_process_connections_do_not_both_claim(self):
        barrier=threading.Barrier(2)
        def run(index):
            barrier.wait()
            return claim(self.devices[index],str(index),self.text,100,102,now=103)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results=list(pool.map(run,range(2)))
        self.assertEqual(sorted(r['action'] for r in results),['allow','suppress'])

    def test_same_question_repeated_later_is_allowed(self):
        claim(self.devices[0],'first',self.text,100,102,now=103)
        self.assertEqual(claim(self.devices[1],'later',self.text,105,107,now=108)['action'],'allow')

    def test_unrelated_simultaneous_conversation_is_allowed(self):
        claim(self.devices[0],'first',self.text,100,102,now=103)
        self.assertEqual(claim(self.devices[1],'other','Włącz światło w kuchni',100,102,now=103)['action'],'allow')

    def test_one_word_requires_tightly_aligned_speech(self):
        claim(self.devices[0],'first','Tak',100,101,now=102)
        self.assertEqual(claim(self.devices[1],'late','Tak',100.5,101.5,now=102)['action'],'allow')

    def test_retry_is_idempotent_and_preserves_both_fingerprints(self):
        app=self.devices[0]
        claim(app,'same',self.text,100,102,now=103)
        revised='Jaka będzie jutro pogoda w Krakowie'
        self.assertEqual(claim(app,'same',revised,100,102,now=104)['action'],'allow')
        for index,text in enumerate((self.text,revised)):
            self.assertEqual(claim(self.devices[1],str(index),text,100,102,now=105)['action'],'suppress')

    def test_duplicate_from_same_device_is_not_cross_device_suppressed(self):
        claim(self.devices[0],'one',self.text,100,102,now=103)
        self.assertEqual(claim(self.devices[0],'two',self.text,100,102,now=103)['action'],'allow')

    def test_typical_punctuation_and_accents_do_not_prevent_match(self):
        self.assertTrue(matching(fingerprint('Włącz światło, w kuchni!'),fingerprint('wlacz swiatlo w kuchni')))
        self.assertFalse(matching(fingerprint('Włącz światło w kuchni'),fingerprint('Wyłącz światło w kuchni')))

    def test_short_commands_do_not_get_fuzzy_matching(self):
        self.assertFalse(matching(fingerprint('Ustaw timer pięć minut'),fingerprint('Ustaw timer dziesięć minut')))

    def test_long_transcript_cannot_be_matched_by_a_truncated_prefix(self):
        self.assertIsNone(fingerprint(' '.join(['słowo']*128)))

    def test_missing_or_invalid_times_cannot_claim(self):
        for start,end in ((None,102),(100,float('nan')),(100,99),(100,200)):
            self.assertEqual(claim(self.devices[0],'invalid',self.text,start,end,now=103)['action'],'allow')
        self.assertFalse(db_path(self.app).exists())

    def test_shadow_mode_observes_without_suppression_or_database(self):
        (self.app/'speaker_arbitration.json').write_text('{"mode":"shadow"}')
        self.assertEqual(claim(self.devices[0],'one',self.text,100,102,now=103)['action'],'allow')
        self.assertFalse(db_path(self.app).exists())

    def test_only_hashes_are_retained_and_history_is_pruned(self):
        claim(self.devices[0],'first',self.text,100,102,now=103)
        path=db_path(self.app)
        with sqlite3.connect(path) as db:
            document=db.execute('SELECT fingerprints FROM utterance_claims').fetchone()[0]
            self.assertNotIn('pogoda',document);self.assertNotIn(self.text,document)
            self.assertEqual(len(json.loads(document)[0]['whole']),32)
        claim(self.devices[1],'later',self.text,300,302,now=303)
        with sqlite3.connect(path) as db:self.assertEqual(db.execute('SELECT count(*) FROM utterance_claims').fetchone()[0],1)

    def test_database_failure_does_not_break_voice_service(self):
        path=db_path(self.app);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'broken')
        self.assertEqual(claim(self.devices[0],'one',self.text,100,102,now=103)['reason'],'utterance_coordinator_unavailable')
