import base64,queue,threading,unittest
from unittest.mock import Mock
from device_agent_bridge import Agent
from device_agent_protocol import Output

def frame(request_id,data):return {'type':'frame','request_id':request_id,'data':base64.b64encode(data).decode()}

class CorrelationTests(unittest.TestCase):
    def agent(self,messages):
        agent=Agent.__new__(Agent);agent.lock=threading.Lock();agent.closed=False;agent.serial=0
        agent.messages=queue.Queue();agent._send=Mock()
        for message in messages:agent.messages.put(message)
        return agent
    def test_disconnect_cannot_poison_next_turn(self):
        agent=self.agent([frame(1,b'old-start'),frame(1,b'old-tail'),{'type':'end_conversation','request_id':1},{'type':'complete','request_id':1},frame(2,b'new'),{'type':'complete','request_id':2}])
        closed=Mock();closed.sendall.side_effect=ConnectionError('closed')
        with self.assertRaises(ConnectionError):agent.callback(b'a',closed,3,0)
        live=Mock();agent.callback(b'b',live,5,0)
        live.sendall.assert_called_once_with(b'new');live.end_conversation.assert_not_called()
        self.assertEqual([call.args[0]['request_id'] for call in agent._send.call_args_list],[1,2])
    def test_delayed_complete_cannot_finish_next_turn(self):
        agent=self.agent([{'type':'complete','request_id':0},frame(1,b'valid'),{'type':'complete','request_id':1}])
        output=Mock();agent.callback(b'a',output,1,0)
        output.sendall.assert_called_once_with(b'valid')
    def test_closed_pipe_still_fails_promptly(self):
        agent=self.agent([{'type':'closed'}])
        with self.assertRaises(RuntimeError):agent.callback(b'a',Mock(),1,0)
    def test_each_output_retains_its_own_request_identity(self):
        messages=[];old=Output(messages.append,1);new=Output(messages.append,2)
        new.sendall(b'new');old.sendall(b'late');old.end_conversation()
        self.assertEqual([m['request_id'] for m in messages],[2,1,1])
    def test_current_error_is_not_treated_as_complete(self):
        agent=self.agent([{'type':'error','request_id':1,'error_type':'ValueError'}])
        with self.assertRaises(RuntimeError):agent.callback(b'a',Mock(),1,0)
