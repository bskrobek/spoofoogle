import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from panel_data import atomic_json,read_json
from device_manager import Supervisor
from device_onboarding import profile_path,key_for

class SetupPromotionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'app';self.root.mkdir();self.key=key_for('device')
        self.supervisor=Supervisor(self.root);self.process=Mock();self.process.poll.return_value=None
        self.worker={'mode':'setup','process':self.process,'deadline':123,'ip':'192.168.50.30'}
        self.supervisor.workers[self.key]=self.worker
        atomic_json(profile_path(self.root,self.key),{'id':'device','ip':'192.168.50.30','state':'testing'})
    def test_promotion_keeps_existing_transport_and_removes_setup_deadline(self):
        with patch('device_agent_environment.binding_for'),patch('device_onboarding.transport_verified',return_value=True),patch('device_manager.subprocess.Popen') as launch:
            self.supervisor.promote(self.key)
        launch.assert_not_called();self.assertIs(self.worker['process'],self.process)
        self.assertIsNone(self.worker['deadline']);self.assertEqual(self.worker['mode'],'agent')
        self.assertEqual(read_json(profile_path(self.root,self.key),{})['desired_mode'],'agent')
    def test_unverified_transport_cannot_be_promoted(self):
        with patch('device_agent_environment.binding_for'),patch('device_onboarding.transport_verified',return_value=False):
            with self.assertRaises(ValueError):self.supervisor.promote(self.key)
        self.assertEqual(self.worker['mode'],'setup');self.assertEqual(self.worker['deadline'],123)
    def test_regular_test_cannot_be_promoted(self):
        self.worker['mode']='test'
        with self.assertRaises(ValueError):self.supervisor.promote(self.key)
