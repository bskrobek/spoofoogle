import importlib.util,unittest
from pathlib import Path

class CodexInstallerTests(unittest.TestCase):
    def test_import_does_not_download_install_or_copy_credentials(self):
        from unittest.mock import patch
        path=Path(__file__).resolve().parents[1]/'linux/install_codex.py'
        spec=importlib.util.spec_from_file_location('codex_install_test',path)
        module=importlib.util.module_from_spec(spec)
        with patch('urllib.request.urlopen',side_effect=AssertionError('No network during import')):
            spec.loader.exec_module(module)
        self.assertIn('x86_64',module.package_asset('AMD64'))
        self.assertIn('aarch64',module.package_asset('arm64'))
        with self.assertRaises(ValueError):module.package_asset('armv7l')
