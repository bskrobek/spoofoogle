import unittest
from unittest.mock import patch
import agent_preferences as prefs
import codex_backend

class CLIControlsTests(unittest.TestCase):
    def test_model_validation(self):
        self.assertEqual(prefs.validate({'cli_model':'gpt-6.1-sol'})['cli_model'],'gpt-6.1-sol')
        self.assertEqual(prefs.validate({})['cli_model'],'')
        for value in ('--help','x y','x\ny',None):
            with self.assertRaises(ValueError):prefs.validate({'cli_model':value})

    def test_selected_model_uses_saved_preference(self):
        with patch.object(prefs,'load',return_value={'cli_model':'test-model'}):
            self.assertEqual(prefs.selected_model(),'test-model')

    def test_legacy_command_receives_model_and_effort(self):
        with patch.object(codex_backend,'executable',return_value='codex'),patch.object(codex_backend,'selected_model',return_value='test-model'),patch.object(codex_backend,'disabled_mcp_args',return_value=[]),patch.object(codex_backend,'load_agent_preferences',return_value={'reasoning_effort':'high'}):
            command=codex_backend.command('result.txt')
        self.assertEqual(command[command.index('--model')+1],'test-model')
        self.assertIn('model_reasoning_effort="high"',command)
