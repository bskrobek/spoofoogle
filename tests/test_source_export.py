import tempfile,unittest
from pathlib import Path
import importlib.util

spec=importlib.util.spec_from_file_location('build_source',Path(__file__).resolve().parents[1]/'tools/build_source.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class SourceExportTests(unittest.TestCase):
    def test_only_allowlisted_source_is_exported(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            for name in ('app/device_manager.py','app/openai_credentials.json','runtime/token.txt','app/assets/certs/key.pem','app/bootstrap_replies/private.bin','app/panel/app.js','tests/test_example.py','linux/local_private_tool.py','linux/requirements.lock.txt','linux/requirements.txt'):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('synthetic')
            files={name.as_posix() for name,_ in module.selected_files(root)}
            self.assertEqual(files,{'app/device_manager.py','app/panel/app.js','tests/test_example.py','linux/requirements.txt'})

    def test_private_key_in_otherwise_allowed_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);(root/'app').mkdir()
            (root/'app/accidental.py').write_text('-----BEGIN '+'PRIVATE KEY-----\nsynthetic\n')
            with self.assertRaisesRegex(ValueError,'Private key'):list(module.selected_files(root))

    def test_symlink_cannot_export_an_unrelated_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);(root/'app').mkdir();(root/'secret').write_text('synthetic')
            (root/'app/accidental.py').symlink_to(root/'secret')
            with self.assertRaisesRegex(ValueError,'Symlink'):list(module.selected_files(root))
