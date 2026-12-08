import unittest
from network_trace import NetworkTrace

class NetworkTraceTests(unittest.TestCase):
    def test_trace_is_bounded_and_keeps_latest_events(self):
        trace=NetworkTrace(2)
        for index in range(3):trace.add('tcp',destination='192.0.2.1',source_port=index,destination_port=443,flags='S')
        self.assertEqual([e['source_port'] for e in trace.snapshot()],[1,2])

    def test_payload_and_unknown_events_are_rejected(self):
        trace=NetworkTrace()
        with self.assertRaises(ValueError):trace.add('tcp',payload='private')
        with self.assertRaises(ValueError):trace.add('audio')
        self.assertEqual(trace.snapshot(),[])

    def test_snapshot_is_independent(self):
        trace=NetworkTrace();snapshot=trace.snapshot()
        trace.add('dns',name='assistant-s3-pa.googleapis.com',qtype=1,destination='192.168.50.1')
        self.assertEqual(snapshot,[])
        self.assertEqual(trace.snapshot()[0]['kind'],'dns')
