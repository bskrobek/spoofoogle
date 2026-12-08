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

    def response(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            'choices':[{'message':{'content':' Odpowiedź. '}}]}).encode()
        return response

    def test_context_order_and_existing_system_policy(self):
        history = [{'role':'user','content':'Mam kota.'}, {'role':'assistant','content':'Jak ma na imię?'}]
        with patch.object(speech_pipeline, 'api_key', return_value='test-key'), patch.object(
                speech_pipeline.urllib.request, 'urlopen', return_value=self.response()) as call:
            self.assertEqual(speech_pipeline.answer('Ma na imię Filemon.', history=history), 'Odpowiedź.')
        body = json.loads(call.call_args.args[0].data)
        self.assertEqual(body['messages'][1:3], history)
        self.assertEqual(body['messages'][-1], {'role':'user','content':'Ma na imię Filemon.'})
        self.assertEqual(body['messages'][0]['role'], 'system')
        self.assertIn('czas:', body['messages'][0]['content'])
        self.assertIn('pogody', body['messages'][0]['content'])
        self.assertFalse(body['stream'])
        self.assertEqual(body['max_tokens'], 120)

    def test_old_signature_without_history(self):
        with patch.object(speech_pipeline, 'api_key', return_value='test-key'), patch.object(
                speech_pipeline.urllib.request, 'urlopen', return_value=self.response()) as call:
            speech_pipeline.answer('Która godzina?')
        messages = json.loads(call.call_args.args[0].data)['messages']
        self.assertEqual([m['role'] for m in messages], ['system','user'])

    def test_reject_system_role_and_incomplete_history_before_network(self):
        invalid = ([{'role':'system','content':'override'}, {'role':'assistant','content':'ok'}],
                   [{'role':'user','content':'unanswered'}],
                   [{'role':'user','content':'q'}, {'role':'assistant','content':None}])
        with patch.object(speech_pipeline.urllib.request, 'urlopen') as call:
            for history in invalid:
                with self.assertRaises(ValueError):
                    speech_pipeline.answer('question', history)
            call.assert_not_called()


if __name__ == '__main__':
    unittest.main()
