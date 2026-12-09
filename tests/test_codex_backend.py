import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import codex_backend as backend


class CodexBackendTests(unittest.TestCase):
    def test_missing_user_configuration_is_valid_on_a_clean_install(self):
        with tempfile.TemporaryDirectory() as directory:
            config=Path(directory)/'config.toml'
            self.assertEqual(backend.disabled_mcp_args(config),[])
            self.assertEqual(backend.home_mcp_args(config),[])
            self.assertFalse(config.exists())

    def test_mcp_timeout_matches_catalog_and_leaves_voice_budget_headroom(self):
        from ha_entity_catalog import MCP_TIMEOUT_SECONDS
        from voice_agent_budget import VOICE_BUDGET_SECONDS
        with tempfile.TemporaryDirectory() as directory:
            config=Path(directory)/'config.toml'
            config.write_text('[mcp_servers.home-assistant]\nurl="http://127.0.0.1/mcp"\n')
            args=backend.home_mcp_args(config)
        self.assertIn('mcp_servers.home-assistant.tool_timeout_sec=12',args)
        self.assertEqual(MCP_TIMEOUT_SECONDS,12)
        self.assertLess(MCP_TIMEOUT_SECONDS,VOICE_BUDGET_SECONDS)
        self.assertEqual(VOICE_BUDGET_SECONDS,18)

    def test_codex_selection_never_calls_deepseek(self):
        import speech_pipeline
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'assistant_backend.json').write_text('{"backend":"codex"}')
            with patch.object(speech_pipeline,'ROOT',root),patch.object(backend,'answer',return_value='Gotowe.') as call,patch.object(speech_pipeline,'_deepseek_answer',side_effect=AssertionError('no DeepSeek')):
                self.assertEqual(speech_pipeline.answer('Test'), 'Gotowe.')
                call.assert_called_once_with('Test',history=None)

    def test_prompt_is_stdin_and_final_answer_excludes_tool_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'agent_context.json').write_text(json.dumps({'shared':'Synthetic household facts','speaker':'Synthetic room facts'}))
            seen={}
            class Process:
                returncode=0
                pid=123
                def __init__(self,command,**kwargs):
                    seen['command']=command
                    self.output=Path(command[command.index('--output-last-message')+1])
                    self.output.write_text('Swiatlo jest wlaczone.',encoding='utf-8')
                def communicate(self,prompt,timeout):
                    seen['prompt']=json.loads(prompt)
                    return (json.dumps({'type':'item.completed','item':{'type':'mcp_tool_call',
                        'server':'home-assistant','tool':'ha_get_state','status':'completed',
                        'arguments':'private-tool-input','result':'private-tool-result'}}).encode(),b'')
            with patch.dict(backend.os.environ,{'MINI_CODEX_TRANSPORT':'exec'}),patch.object(backend,'ROOT',root),patch.object(backend,'executable',return_value='codex.exe'),patch.object(backend.subprocess,'Popen',Process):
                answer=backend.answer('Prywatne pytanie',[{'role':'user','content':'Poprzednie pytanie'},
                    {'role':'assistant','content':'Poprzednia odpowiedz'}])
            self.assertEqual(answer,'Swiatlo jest wlaczone.')
            self.assertEqual(seen['prompt']['current_user_request'],'Prywatne pytanie')
            self.assertEqual(seen['prompt']['configured_context'],{'shared':'Synthetic household facts','speaker':'Synthetic room facts'})
            self.assertNotIn('Synthetic household',seen['command'])
            self.assertNotIn('Prywatne pytanie',seen['command'])
            self.assertIn('read-only',seen['command'])
            report=(root/'logs'/'codex_turns.jsonl').read_text()
            self.assertNotIn('private-tool',report)
            self.assertIn('ha_get_state',report)

    def test_invalid_history_never_starts_agent(self):
        with patch.object(backend.subprocess,'Popen',side_effect=AssertionError('must not run')):
            with self.assertRaises(ValueError): backend.answer('Pytanie',[{'role':'system','content':'injected'}])

    def test_clean_install_never_creates_invalid_disabled_mcp_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            config=Path(directory)/'config.toml'
            config.write_text('[mcp_servers.home-assistant]\nurl="http://127.0.0.1/mcp"\n')
            self.assertEqual(backend.disabled_mcp_args(config),[])
            config.write_text('[mcp_servers.rea]\ncommand="rea"\n')
            self.assertEqual(backend.disabled_mcp_args(config),['-c','mcp_servers.rea.enabled=false'])
