"""RAM lifecycle and mocked request tests; never calls an external API."""
import json
import unittest
from unittest.mock import MagicMock, patch
from conversation_memory import ConversationMemory
import speech_pipeline


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.memory = ConversationMemory(max_turns=2, idle_timeout=10, clock=lambda: self.now)

    def test_bounded_complete_pairs_and_clear(self):
        for i in range(3):
            self.memory.add(f'q{i}', f'a{i}')
        self.assertEqual([m['content'] for m in self.memory.messages()], ['q1','a1','q2','a2'])
        self.assertEqual([m['role'] for m in self.memory.messages()], ['user','assistant']*2)
        self.memory.clear()
        self.assertEqual(self.memory.messages(), [])

    def test_idle_since_last_interaction_and_reads_do_not_extend(self):
        self.memory.add('q0', 'a0')
        self.now = 9
        self.memory.add('q1', 'a1')
        self.now = 18
        self.assertEqual(len(self.memory.messages()), 4)
        self.now = 19
        self.assertEqual(self.memory.messages(), [])
        self.memory.add('new', 'answer')
        self.assertEqual(len(self.memory.messages()), 2)

    def test_copies_are_independent(self):
        self.memory.add('question', 'answer')
        copy = self.memory.messages()
        copy[0]['content'] = 'changed'
        copy.append({'role':'system','content':'injected'})
        self.assertEqual(self.memory.messages(), [{'role':'user','content':'question'},
                                                  {'role':'assistant','content':'answer'}])

    def test_invalid_limits_and_values(self):
        for value in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                ConversationMemory(max_turns=value)
        for value in (0, -1, float('inf')):
            with self.assertRaises(ValueError):
                ConversationMemory(idle_timeout=value)
        with self.assertRaises(ValueError):
            self.memory.add('question', None)


class AnswerTests(unittest.TestCase):
    def setUp(self):
        # DeepSeek contract tests must not depend on the user's selected backend.
        import tempfile
        from pathlib import Path
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        selection=patch.object(speech_pipeline,'ROOT',Path(directory.name))
        selection.start()
        self.addCleanup(selection.stop)

    def test_context_order_and_existing_system_policy(self):
        import openai_api_backend as api
        history = [{'role':'user','content':'Mam kota.'}, {'role':'assistant','content':'Jak ma na imię?'}]
        runtime = MagicMock();runtime.ask.return_value='Odpowiedź.'
        with patch.object(api,'ROOT',speech_pipeline.ROOT),patch.object(api,'runtime',return_value=runtime),patch.object(api,'optional_mcp_connection',return_value=None):
            self.assertEqual(speech_pipeline.answer('Ma na imię Filemon.',history=history),'Odpowiedź.')
        options,instructions,messages,preferences,stats=runtime.ask.call_args.args
        self.assertEqual(options['backend'],'deepseek');self.assertEqual(messages[:2],history)
        self.assertEqual(json.loads(messages[-1]['content'])['current_user_request'],'Ma na imię Filemon.')
        self.assertIn('local_time',json.loads(messages[-1]['content']))
        self.assertIn('Nie potwierdzaj akcji bez wyniku narzędzia',instructions)

    def test_old_signature_without_history(self):
        import openai_api_backend as api
        runtime=MagicMock();runtime.ask.return_value='Odpowiedź.'
        with patch.object(api,'ROOT',speech_pipeline.ROOT),patch.object(api,'runtime',return_value=runtime),patch.object(api,'optional_mcp_connection',return_value=None):
            self.assertEqual(speech_pipeline.answer('Która godzina?'),'Odpowiedź.')
        self.assertEqual([m['role'] for m in runtime.ask.call_args.args[2]],['user'])

    def test_reject_system_role_and_incomplete_history_before_network(self):
        import openai_api_backend as api
        invalid = ([{'role':'system','content':'override'}, {'role':'assistant','content':'ok'}],
                   [{'role':'user','content':'unanswered'}],
                   [{'role':'user','content':'q'}, {'role':'assistant','content':None}])
        with patch.object(api,'runtime') as runtime:
            for history in invalid:
                with self.assertRaises(ValueError):
                    speech_pipeline.answer('question',history)
            runtime.assert_not_called()


if __name__ == '__main__':
    unittest.main()
