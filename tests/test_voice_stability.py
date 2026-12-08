import json,tempfile,time,unittest,threading
from pathlib import Path
from unittest.mock import Mock,patch
import voice_agent_budget as budget
import stt_once

class BudgetTests(unittest.TestCase):
    def test_normal_answer(self):
        self.assertEqual(budget.bounded_voice_answer(lambda:'OK')(),'OK')
    def test_timeout_closes_session_and_never_replays(self):
        session=Mock();calls=[];release=threading.Event()
        def action():
            calls.append(1);budget.attach_session(session);release.wait(.5);return 'late'
        with patch.object(budget,'VOICE_BUDGET_SECONDS',.02):
            answer=budget.bounded_voice_answer(action)()
        release.set()
        self.assertIn('Sprawdź stan',answer);session.close.assert_called_once();self.assertEqual(calls,[1])
    def test_timeout_before_session_ready_prevents_dispatch(self):
        release=threading.Event();dispatched=[];finished=threading.Event()
        def action():
            release.wait(.5)
            try:budget.attach_session(Mock());dispatched.append(True)
            finally:finished.set()
        with patch.object(budget,'VOICE_BUDGET_SECONDS',.01):budget.bounded_voice_answer(action)()
        release.set();finished.wait(1);self.assertEqual(dispatched,[])

class CaptureTests(unittest.TestCase):
    def test_expired_capture_never_writes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'app';directory=Path(d)/'runtime/stt_once';directory.mkdir(parents=True)
            (directory/'request.json').write_text(json.dumps({'state':'waiting','expires_at':time.time()-1}))
            stt_once.capture(root,b'audio');self.assertFalse((directory/'sample.flac').exists())
    def test_capture_is_single_use(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'app';directory=Path(d)/'runtime/stt_once';directory.mkdir(parents=True)
            (directory/'request.json').write_text(json.dumps({'state':'waiting','expires_at':time.time()+30}))
            stt_once.capture(root,b'first');stt_once.capture(root,b'second')
            self.assertEqual((directory/'sample.flac').read_bytes(),b'first')
            self.assertFalse((directory/'request.json').exists())

class SpeechSettingsTests(unittest.TestCase):
    def test_models_and_beams(self):
        from speech_preferences import validate
        self.assertEqual(validate({'whisper_model':'small','whisper_beam_size':3})['whisper_model'],'small')
        for value in (True,0,9):
            with self.assertRaises(ValueError):validate({'whisper_beam_size':value})
        with self.assertRaises(ValueError):validate({'whisper_model':'unknown'})
