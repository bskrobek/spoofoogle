import unittest
from connection_admission import ConnectionAdmission

class AdmissionTests(unittest.TestCase):
    def test_four_persistent_bootstrap_sessions_cannot_block_voice(self):
        admission=ConnectionAdmission()
        bootstrap=[admission.acquire('bootstrap',host=host) for host in ('clients3.google.com','lycraservice-pa.googleapis.com') for _ in range(2)]
        self.assertTrue(all(bootstrap));self.assertIsNone(admission.acquire('bootstrap',host='clients3.google.com'))
        self.assertIsNotNone(admission.acquire('bootstrap',host='gcm-http.googleapis.com'))
        voice=admission.acquire('voice');self.assertIsNotNone(voice)
        probe=admission.acquire('connectivity');self.assertIsNotNone(probe)
        self.assertIsNotNone(admission.acquire('handshake'))
    def test_voice_and_handshakes_are_bounded(self):
        admission=ConnectionAdmission()
        for kind in ('voice','handshake','connectivity'):
            leases=[admission.acquire(kind) for _ in range(admission.limits[kind])]
            self.assertTrue(all(leases));self.assertIsNone(admission.acquire(kind))
            for lease in leases:lease.release()
            self.assertEqual(admission.snapshot()[kind],0)
    def test_release_is_idempotent(self):
        admission=ConnectionAdmission();lease=admission.acquire('voice')
        lease.release();lease.release();self.assertEqual(admission.snapshot()['voice'],0)
    def test_handshake_transition_releases_handshake_capacity(self):
        admission=ConnectionAdmission();handshake=admission.acquire('handshake')
        handshake.release();voice=admission.acquire('voice')
        self.assertEqual(admission.snapshot()['handshake'],0)
        self.assertEqual(admission.snapshot()['voice'],1);voice.release()

    def test_bootstrap_host_limit_is_released_once(self):
        admission=ConnectionAdmission();host='clients3.google.com'
        first=admission.acquire('bootstrap',host=host);second=admission.acquire('bootstrap',host=host)
        self.assertIsNone(admission.acquire('bootstrap',host=host))
        first.release();first.release();self.assertEqual(admission.snapshot()['bootstrap_by_host'][host],1)
        self.assertIsNotNone(admission.acquire('bootstrap',host=host));second.release()
