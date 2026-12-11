"""Regression tests for the five issues reproduced by the source review."""
import importlib.util,json,os,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from panel_data import atomic_json
from mini_timers import Store,Runtime

class TimerCancelAllTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)/'app';self.root.mkdir()
  self.runtime=Runtime.__new__(Runtime);self.runtime.root=self.root;self.runtime.store=Store(self.root)
  self.runtime.lock=threading.RLock();self.runtime.current=None;self.runtime.cancel_event=None
 def test_empty_store_returns_zero_without_error(self):
  with patch('mini_timers.other_timer_owner',return_value=None):
   self.assertIn('0',self.runtime.handle(('cancel_all',{})))
 def test_cancel_all_cancels_cast_rows_once_and_reports_count(self):
  for _ in range(3):self.runtime.store.add(60)
  self.assertIn('3',self.runtime.handle(('cancel_all',{})))
  self.assertFalse(self.runtime.store.active())
  self.assertTrue(all(row['state']=='cancelled' for row in self.runtime.store.list()))
 def test_native_rows_are_not_cancelled_by_cast_scheduler(self):
  key=self.runtime.store.add(60,backend='native')
  self.runtime.handle(('cancel_all',{}))
  self.assertEqual(self.runtime.store.active()[0]['id'],key)
  self.assertEqual(self.runtime.store.active()[0]['state'],'pending')

class InstallerOwnershipTests(unittest.TestCase):
 def setUp(self):
  path=Path(__file__).resolve().parents[1]/'linux/install_generic.py'
  spec=importlib.util.spec_from_file_location('regression_installer',path);self.installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.installer)
 def test_every_generated_unit_is_recognized_on_a_second_install(self):
  for project in ('/srv/spoofoogle','/srv/voice project','/srv/voice%project'):
   units,_=self.installer.render(project,'synthetic','/home/synthetic',True)
   for name,text in units.items():self.assertTrue(self.installer.unit_belongs_to(name,text,project),name)
 def test_units_from_another_installation_are_still_rejected(self):
  units,_=self.installer.render('/srv/other','synthetic','/home/synthetic',True)
  for name,text in units.items():self.assertFalse(self.installer.unit_belongs_to(name,text,'/srv/spoofoogle'))
 def test_misleading_path_prefix_and_wrong_script_are_rejected(self):
  units,_=self.installer.render('/srv/spoofoogle/app-other','synthetic','/home/synthetic',False)
  for name,text in units.items():self.assertFalse(self.installer.unit_belongs_to(name,text,'/srv/spoofoogle'))
  text=self.installer.render('/srv/spoofoogle','synthetic','/home/synthetic',False)[0]['mini-update.service']
  self.assertFalse(self.installer.unit_belongs_to('mini-update.service',text.replace('runner.py','unrelated.py'),'/srv/spoofoogle'))

class LocalizedBudgetTests(unittest.TestCase):
 def test_both_timeout_branches_follow_the_selected_response_language_and_never_replay(self):
  import voice_agent_budget as budget
  from speech_system_messages import message
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)
   for language,voice in [('pl','pl_PL-gosia-medium'),('en','en_US-lessac-medium'),('de','de_DE-thorsten-medium')]:
    atomic_json(root/'speech_preferences.json',{'speech_language':language,'piper_voice':voice})
    expected=message(root,'Odpowied\u017a trwa\u0142a zbyt d\u0142ugo. Sprawd\u017a stan urz\u0105dzenia przed ponowieniem.')
    calls=[]
    def fails():calls.append(1);raise TimeoutError('synthetic')
    self.assertEqual(budget.bounded_voice_answer(fails,root=lambda:root)(),expected);self.assertEqual(calls,[1])
    release=threading.Event();calls=[]
    def stalls():calls.append(1);release.wait(1);return 'late'
    try:
     with patch.object(budget,'VOICE_BUDGET_SECONDS',.01):
      self.assertEqual(budget.bounded_voice_answer(stalls,root=lambda:root)(),expected)
    finally:release.set()
    self.assertEqual(calls,[1])
