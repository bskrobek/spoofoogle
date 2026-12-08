import base64,json,queue,threading,unittest
from types import SimpleNamespace
from unittest.mock import Mock
from device_agent_bridge import Agent
from device_agent_process import run_requests
from device_agent_protocol import Output
from voice_agent_budget import VoiceTurnCancelled

class AgentCancellationTests(unittest.TestCase):
    def test_reset_racing_with_a_frame_still_cancels_the_child(self):
        agent=Agent.__new__(Agent);agent.serial=0;agent.closed=False;agent.lock=threading.Lock();agent.messages=queue.Queue()
        state=[False];sent=[]
        class Target:
            def cancelled(self):return state[0]
            def sendall(self,frame):state[0]=True;raise ConnectionError('Stream reset')
        def send(message):
            sent.append(message)
            if message['type']=='request':agent.messages.put({'type':'frame','request_id':1,'data':base64.b64encode(b'audio').decode()})
            else:agent.messages.put({'type':'complete','request_id':1})
        agent._send=send
        with self.assertRaises(VoiceTurnCancelled):agent.callback(b'audio',Target(),3,0)
        self.assertEqual(sent[-1],{'type':'cancel','request_id':1})

    def test_ipc_output_stops_both_audio_and_conversation_control(self):
        sent=[];cancelled=threading.Event();output=Output(sent.append,1,cancelled)
        cancelled.set()
        with self.assertRaises(VoiceTurnCancelled):output.sendall(b'stale')
        with self.assertRaises(VoiceTurnCancelled):output.end_conversation()
        self.assertEqual(sent,[])

    def test_reader_cancels_active_request_without_cancelling_the_next_one(self):
        incoming=queue.Queue();entered=threading.Event();sent=[]
        class Input:
            def __iter__(self):return self
            def __next__(self):return json.dumps(incoming.get(timeout=2)).encode()+b'\n'
        def request(number):return {'type':'request','request_id':number,'data':base64.b64encode(b'audio').decode(),'stream':3,'sequence':0,'capture_ended_at':123.5,'acoustic_context':{'token':'observation'}}
        def callback(raw,output,*args):
            self.assertEqual(output.capture_ended_at,123.5)
            self.assertEqual(output.acoustic_context,{'token':'observation'})
            if output.request_id==1:
                entered.set();self.assertTrue(output.cancel_event.wait(1));output.sendall(b'stale')
            else:
                self.assertFalse(output.cancelled());output.sendall(b'fresh')
        def send(message):
            sent.append(message)
            if message.get('type')=='error' and message.get('request_id')==1:incoming.put(request(2))
            if message.get('type')=='complete' and message.get('request_id')==2:incoming.put({'type':'close'})
        def cancel():
            if entered.wait(1):incoming.put({'type':'cancel','request_id':1})
        feeder=threading.Thread(target=cancel);feeder.start();incoming.put(request(1))
        run_requests(SimpleNamespace(question=callback),Input(),send);feeder.join()
        self.assertTrue(any(m.get('error_type')=='VoiceTurnCancelled' for m in sent))
        self.assertEqual([m['request_id'] for m in sent if m['type']=='frame'],[2])
        self.assertTrue(any(m.get('type')=='complete' and m.get('request_id')==2 for m in sent))

    def test_bridge_sends_scoped_cancel_and_discards_late_frames(self):
        agent=Agent.__new__(Agent);agent.serial=0;agent.closed=False;agent.lock=threading.Lock();agent.messages=queue.Queue()
        state=[False];sent=[];frames=[]
        class Target:
            capture_ended_at=123.5
            acoustic_context={'token':'observation'}
            def cancelled(self):return state[0]
            def sendall(self,frame):frames.append(frame)
        def send(message):
            sent.append(message)
            if message['type']=='request':
                state[0]=True
                agent.messages.put({'type':'frame','request_id':1,'data':base64.b64encode(b'stale').decode()})
            else:agent.messages.put({'type':'complete','request_id':1})
        agent._send=send
        with self.assertRaises(VoiceTurnCancelled):agent.callback(b'audio',Target(),3,0)
        self.assertEqual(sent[-1],{'type':'cancel','request_id':1});self.assertEqual(frames,[])
        self.assertEqual(sent[0]['capture_ended_at'],123.5)
        self.assertEqual(sent[0]['acoustic_context'],{'token':'observation'})

    def test_closed_stream_does_not_dispatch_a_new_ipc_request(self):
        agent=Agent.__new__(Agent);agent.closed=False;agent.lock=threading.Lock();agent._send=Mock()
        class Target:
            def cancelled(self):return True
        with self.assertRaises(VoiceTurnCancelled):agent.callback(b'audio',Target(),3,0)
        agent._send.assert_not_called()
