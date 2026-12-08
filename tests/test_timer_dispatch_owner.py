import concurrent.futures,json,tempfile,threading,unittest
from pathlib import Path
from mini_timers import Store,parse,timer_dispatch_scope,DuplicateTimerCommand

class TimerDispatchOwnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.project=Path(self.tmp.name);app=self.project/'app';app.mkdir()
        (app/'linux_network.json').write_text('{}')
        (app/'speaker_arbitration.json').write_text('{"mode":"active"}')
        self.devices=[]
        for key in ('1111222233334444','5555666677778888'):
            target=self.project/'runtime/device_agents'/key/'app';target.mkdir(parents=True)
            (target/'linux_network.json').symlink_to(app/'linux_network.json')
            self.devices.append(target)

    def create(self,index,seconds=60,start=100,token=None):
        app=self.devices[index]
        with timer_dispatch_scope(app,token or str(index),start,start+1.84):return Store(app).add(seconds,backend='native')

    def test_recorded_timer_race_creates_only_one_row_across_devices(self):
        barrier=threading.Barrier(2)
        def run(index):
            barrier.wait()
            try:self.create(index,start=100+index*.106);return 'created'
            except DuplicateTimerCommand:return 'suppressed'
        with concurrent.futures.ThreadPoolExecutor(2) as pool:results=list(pool.map(run,range(2)))
        self.assertEqual(sorted(results),['created','suppressed'])
        self.assertEqual(sum(len(Store(app).list()) for app in self.devices),1)

    def test_different_transcripts_of_same_timer_command_share_owner(self):
        for index,text in enumerate(('ustaw timer minutę','Ustaw ta imerna minutę.')):
            command=parse(text);self.assertEqual(command[1]['seconds'],60)
            if not index:self.create(index,command[1]['seconds'])
            else:
                with self.assertRaises(DuplicateTimerCommand):self.create(index,command[1]['seconds'])

    def test_different_durations_and_later_commands_remain_independent(self):
        self.create(0,60)
        self.create(1,120)
        self.create(1,60,start=110,token='later')
        self.assertEqual(sum(len(Store(app).list()) for app in self.devices),3)

    def test_scope_is_removed_after_error_and_does_not_affect_panel_actions(self):
        self.create(0)
        with self.assertRaises(DuplicateTimerCommand):self.create(1)
        Store(self.devices[1]).add(60,backend='native')
        self.assertEqual(len(Store(self.devices[1]).list()),1)

    def test_unavailable_shared_coordinator_cannot_create_a_second_timer(self):
        path=self.project/'runtime/speaker_arbitration.sqlite3';path.write_bytes(b'broken')
        with self.assertRaises(RuntimeError):self.create(0)
        self.assertEqual(Store(self.devices[0]).list(),[])

    def test_timer_like_asr_errors_get_local_clarification_not_an_action(self):
        self.assertEqual(parse('We one timer.')[0],'clarify')
        self.assertEqual(parse('Do you want Timer?')[0],'clarify')
        self.assertIsNone(parse('co to jest timer'))
        self.assertEqual(parse('Wyłącz ta imer.'),('cancel',{'name':''}))
