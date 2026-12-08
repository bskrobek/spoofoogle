import hashlib,json,tarfile,tempfile,unittest,zipfile
from pathlib import Path
from build_source import build

class SourceArchiveTests(unittest.TestCase):
 def test_export_excludes_installation_and_normalizes_archive_owner_metadata(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'source';(root/'app').mkdir(parents=True)
   (root/'app/device_manager.py').write_text('# synthetic source\n')
   (root/'app/speech_preferences.json').write_text('{"private":"not-for-export"}')
   (root/'install.sh').write_text('#!/bin/bash\n')
   result=build(root,Path(d)/'public')
   self.assertFalse((Path(result['directory'])/'app/speech_preferences.json').exists())
   with tarfile.open(result['archive']) as package:
    for item in package:
     self.assertEqual((item.uid,item.gid,item.uname,item.gname,item.mtime),(0,0,'','',0))
   with zipfile.ZipFile(result['zip']) as package:
    self.assertTrue(all(info.date_time==(2020,1,1,0,0,0) for info in package.infolist()))
 def test_same_source_produces_identical_archives_in_different_parent_directories(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'source';(root/'app').mkdir(parents=True);(root/'app/device_manager.py').write_text('# fixture\n')
   one=build(root,Path(d)/'one'/'Spoofoogle');two=build(root,Path(d)/'two'/'Spoofoogle')
   for name in ('archive','zip'):
    self.assertEqual(hashlib.sha256(Path(one[name]).read_bytes()).digest(),hashlib.sha256(Path(two[name]).read_bytes()).digest())
