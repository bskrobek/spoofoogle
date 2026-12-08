import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from mini_timers import command_for,parse,Store,Runtime,handle
from native_timer_probe import consume,confirmation

class TimerClarificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'bath/app';self.root.mkdir(parents=True)
        (self.root/'timer_settings.json').write_text('{"enabled":true,"native_voice":true,"native_only":true}')

    def test_exact_requested_two_minutes_parses_without_guessing(self):
        self.assertEqual(parse('Ustaw timer na 2 minuty'),('create',{'seconds':120,'name':''}))

    def test_recorded_bad_transcription_asks_for_duration_and_does_not_create(self):
        self.assertEqual(command_for('Ustaw Timer na jedno minutę.',self.root)[0],'invalid')
        self.assertEqual(Store(self.root).list(),[])

    def test_bare_duration_without_pending_request_has_no_effect(self):
        self.assertIsNone(command_for('Dwie minuty.',self.root))
        self.assertFalse((self.root.parent/'runtime/timers.sqlite3').exists())

    def test_clarification_creates_native_timer_with_explicit_duration(self):
        self.assertIsNone(consume('Ustaw Timer na jedno minutę.',self.root))
        result=consume('Na dwie minuty, proszę.',self.root)
        self.assertIsNotNone(result)
        row=Store(self.root).list()[0]
        self.assertEqual(row['duration'],120);self.assertEqual(row['backend'],'native')
        self.assertEqual(confirmation(result,self.root),'Ustawiono timer na 2 min.')
        self.assertIsNone(consume('Dwie minuty',self.root))
        self.assertEqual(len(Store(self.root).list()),1)

    def test_recorded_one_minute_reply_is_consumed_only_as_clarification(self):
        command_for('Ustaw Timer na jedno minutę.',self.root)
        result=consume('Jedna minuta.',self.root)
        self.assertIsNotNone(result);self.assertEqual(Store(self.root).list()[0]['duration'],60)

    def test_expired_clarification_cannot_start_a_timer(self):
        command_for('ustaw timer na nieznany czas',self.root,now=100)
        self.assertIsNone(command_for('dwie minuty',self.root,now=146))

    def test_unrelated_question_clears_pending_duration(self):
        command_for('ustaw timer na nieznany czas',self.root)
        self.assertIsNone(command_for('Ile to dwa plus dwa?',self.root))
        self.assertIsNone(command_for('dwie minuty',self.root))

    def test_other_room_cannot_consume_bathroom_clarification(self):
        other=self.root.parent.parent/'office/app';other.mkdir(parents=True)
        command_for('ustaw timer na nieznany czas',self.root)
        self.assertIsNone(command_for('dwie minuty',other))
        self.assertEqual(command_for('dwie minuty',self.root)[1]['seconds'],120)

    def test_number_without_unit_does_not_assume_minutes(self):
        command_for('ustaw timer na nieznany czas',self.root)
        self.assertEqual(command_for('dwa',self.root)[0],'invalid')
        self.assertEqual(command_for('dwie minuty',self.root)[1]['seconds'],120)

    def test_unit_without_number_does_not_assume_one(self):
        command_for('ustaw timer na nieznany czas',self.root)
        self.assertIsNone(command_for('minuty',self.root))

    def test_mixed_command_is_never_used_as_a_duration_reply(self):
        command_for('ustaw timer na nieznany czas',self.root)
        self.assertIsNone(command_for('dwie minuty i wyłącz światła',self.root))
        self.assertEqual(Store(self.root).list(),[])

    def test_invalid_timer_is_reported_as_error_not_completed_action(self):
        runtime=Runtime.__new__(Runtime);runtime.root=self.root
        with patch('mini_timers.start',return_value=runtime),patch('privacy.metric') as metric,patch('privacy.transcript_diagnostic'):
            response=handle('ustaw timer na jedno minutę',self.root)
        self.assertIn('Podaj liczbę',response)
        report=metric.call_args.args[2]
        self.assertEqual(report['response_type'],'error');self.assertEqual(report['route'],'handled_error')
        self.assertEqual(report['target_count'],0)

    def test_stop_clears_pending_request(self):
        command_for('ustaw timer na nieznany czas',self.root)
        self.assertIsNone(command_for('stop',self.root))
        self.assertIsNone(command_for('dwie minuty',self.root))
