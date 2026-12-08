import json,tempfile,time,unittest
from pathlib import Path
from mini_timers import Store,panel_action,other_timer_owner
from unittest.mock import patch
from native_timer_probe import consume,submitted

class NativeTimerScopeTests(unittest.TestCase):
    def test_other_owner_is_guidance_only_and_preserves_timer(self):
        shared=Path(self.temp.name)/'shared/app';shared.mkdir(parents=True)
        owner=shared.parent/'runtime/device_agents'/('a'*16)/'app';owner.mkdir(parents=True)
        profiles=shared.parent/'runtime/device_profiles';profiles.mkdir()
        (profiles/('a'*16+'.json')).write_text(json.dumps({'name':'Bathroom'}))
        key=Store(owner).add(60,backend='native')
        with patch('speaker_arbitration.shared_app',return_value=shared):
            self.assertIn('Bathroom',other_timer_owner(self.roots[0]))
            self.assertIsNone(other_timer_owner(owner))
        self.assertEqual(Store(owner).active()[0]['id'],key)
        self.assertEqual(Store(owner).active()[0]['state'],'pending')
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.roots=[]
        for index in range(5):
            app=Path(self.temp.name)/str(index)/'app';app.mkdir(parents=True)
            (app/'timer_settings.json').write_text(json.dumps({'enabled':True,'native_voice':True,'native_only':True}))
            (app/'voice_device.json').write_text(json.dumps({'name':'Speaker '+str(index),'model':'Google Home Mini' if index==0 else 'Google Nest Mini'}))
            self.roots.append(app)
    def test_create_and_cancel_are_isolated_across_all_speakers(self):
        ids=[]
        for app in self.roots:
            message,key=consume('Ustaw minutnik na 20 sekund',app)
            self.assertIn(b'timer.CREATE_TIMER',message);ids.append(key)
            self.assertEqual(Store(app).active()[0]['backend'],'native')
            self.assertEqual(Store(app).active()[0]['duration'],20)
        self.assertEqual(len(set(ids)),5)
        result=consume('Anuluj timer',self.roots[2]);message,key=result;self.assertEqual(key,ids[2])
        self.assertIn(b'timer.REMOVE_TIMER',message)
        submitted(result,self.roots[2])
        for i,app in enumerate(self.roots):
            self.assertEqual(Store(app).active()[0]['state'],'cancel_requested' if i==2 else 'pending')
    def test_native_rows_never_enter_cast_scheduler(self):
        for app in self.roots:
            consume('Ustaw timer na sekundę',app)
            self.assertIsNone(Store(app).claim(now=time.time()+2))
    def test_panel_cannot_accidentally_create_cast_timer_in_native_mode(self):
        for app in self.roots:
            with self.assertRaises(ValueError):panel_action({'action':'create','seconds':20},app)
            self.assertFalse(Store(app).active())
    def test_missing_unit_is_not_guessed(self):
        for app in self.roots:
            self.assertIsNone(consume('Ustaw timer na dwadzieścia',app))
            self.assertFalse(Store(app).active())
