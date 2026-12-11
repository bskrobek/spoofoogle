import threading
import time
import unittest
from codex_session import Session


class SessionTests(unittest.TestCase):
    def test_speech_near_capture_limit_is_not_cut_mid_sentence(self):
        from unittest.mock import Mock
        from s3_offline import OfflineS3,Turn
        clock=[21.1]
        server=OfflineS3(b'',lambda *args:None,speech_stop=True,capture_limit=8,clock=lambda:clock[0])
        server.turns[1]=Turn(started=12,last_audio=21,voiced=True,last_voice=21)
        server.finish=Mock()
        server.tick()
        server.finish.assert_not_called()
        clock[0]=27.2
        server.turns[1].last_audio=27.1
        server.turns[1].last_voice=27.1
        server.tick()
        server.finish.assert_called_once_with(1,'capture time limit')

    def test_voice_capture_stops_after_silence_before_fixed_limit(self):
        from unittest.mock import Mock
        from s3_offline import OfflineS3,Turn
        server=OfflineS3(b'',lambda *args:None,speech_stop=True,capture_limit=8,clock=lambda:21.1)
        server.turns[1]=Turn(started=18,last_audio=20.8,voiced=True,last_voice=19.9)
        server.finish=Mock()
        server.tick()
        server.finish.assert_called_once_with(1,'speech followed by silence')

    def test_turn_ignores_commentary_and_other_threads_and_keeps_tools(self):
        session=Session.__new__(Session)
        session.turn_lock=threading.Lock()
        session.thread_id='thread-local'
        session.last_turn=time.monotonic()
        session.pending=[]
        session.rpc=lambda *args,**kwargs:{'turn':{'id':'turn-local'}}
        events=iter([
            {'method':'item/completed','params':{'threadId':'other','item':{'type':'agentMessage','text':'Wrong'}}},
            {'method':'item/completed','params':{'threadId':'thread-local','item':{'type':'agentMessage','phase':'commentary','text':'Working'}}},
            {'method':'item/completed','params':{'threadId':'thread-local','item':{'type':'mcpToolCall','tool':'ha_get_state','status':'completed','result':'private'}}},
            {'method':'item/completed','params':{'threadId':'thread-local','item':{'type':'agentMessage','phase':'final_answer','text':'Gotowe.'}}},
            {'method':'turn/completed','params':{'threadId':'thread-local','turn':{'id':'turn-local','status':'completed'}}}])
        session.next_message=lambda deadline:next(events)
        answer,tools=session.answer('Test')
        self.assertEqual(answer,'Gotowe.')
        self.assertNotIn('result',tools[0])
        self.assertEqual(tools[0]['tool'],'ha_get_state')

    def test_runtime_reasoning_preference_reaches_the_model_turn(self):
        from unittest.mock import Mock,patch
        session=Session.__new__(Session)
        session.turn_lock=threading.Lock();session.thread_id='t';session.last_turn=time.monotonic();session.pending=[]
        session.rpc=Mock(return_value={'turn':{'id':'turn'}})
        events=iter([
            {'method':'item/completed','params':{'threadId':'t','item':{'type':'agentMessage','text':'OK'}}},
            {'method':'turn/completed','params':{'threadId':'t','turn':{'id':'turn','status':'completed'}}}])
        session.next_message=lambda deadline:next(events)
        with patch('codex_session.load_agent_preferences',return_value={'reasoning_effort':'high'}):
            session.answer('synthetic test')
        self.assertEqual(session.rpc.call_args.args[1]['effort'],'high')


class InstructionRefreshTests(unittest.TestCase):
    def test_new_thread_uses_exact_backend_instructions(self):
        from pathlib import Path
        from unittest.mock import Mock,patch
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            workspace=Path(d)/'voice_agent';workspace.mkdir();(workspace/'AGENTS.md').write_text('Exact configured instructions')
            session=Session.__new__(Session);session.workspace=workspace;session.pending=[]
            session.rpc=Mock(return_value={'thread':{'id':'synthetic'}})
            with patch('codex_session.selected_model',return_value='synthetic-current-model'):session.new_thread()
            self.assertEqual(session.rpc.call_args.args[1]['model'],'synthetic-current-model')
            self.assertTrue(session.rpc.call_args.args[1]['developerInstructions'].startswith('Exact configured instructions\n\nOdpowiadaj po polsku (pl),'))
