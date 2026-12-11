import hashlib,json,shutil,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import publish_release as publisher
from prepare_release import prepare,validate_versions

class ReleasePublishingTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name);self.assets=self.root/'assets';self.assets.mkdir()
  self.target='0.8.1';self.tag='v'+self.target;self.commit='a'*40
  self.names=['spoofoogle-'+self.target+'.tar.gz','release.json','SHA256SUMS']
  (self.assets/self.names[0]).write_bytes(b'synthetic archive')
  (self.assets/'release.json').write_text(json.dumps({'version':self.target}))
  (self.assets/'SHA256SUMS').write_text(''.join(hashlib.sha256((self.assets/n).read_bytes()).hexdigest()+'  '+n+'\n' for n in self.names[:2]))
  self.calls=[];self.existing=None;self.corrupt=False;self.remote_commit=self.commit
 def fake_gh(self,*args):
  self.calls.append(args)
  if args[0]=='api':
   path=args[-1]
   if '/git/ref/' in path:return json.dumps({'object':{'type':'commit','sha':self.remote_commit}})
   if '/releases?' in path:return json.dumps([[self.existing] if self.existing else []])
   return json.dumps({'draft':True,'assets':[{'name':n} for n in self.names]})
  if args[:2]==('release','download'):
   destination=Path(args[args.index('--dir')+1])
   for name in self.names:shutil.copyfile(self.assets/name,destination/name)
   if self.corrupt:(destination/self.names[0]).write_bytes(b'corrupt')
  return ''
 def run_publish(self):
  with patch.object(publisher,'gh',side_effect=self.fake_gh):return publisher.publish('example/project',self.tag,self.commit,self.assets)
 def test_publish_only_after_uploaded_bytes_verified(self):
  self.assertTrue(self.run_publish()['published'])
  operations=[c[:2] for c in self.calls]
  self.assertLess(operations.index(('release','create')),operations.index(('release','upload')))
  self.assertLess(operations.index(('release','download')),operations.index(('release','edit')))
  edit=next(c for c in self.calls if c[:2]==('release','edit'))
  self.assertIn('--draft=false',edit);self.assertIn('--prerelease=false',edit)
 def test_public_release_is_never_overwritten(self):
  self.existing={'tag_name':self.tag,'draft':False}
  with self.assertRaisesRegex(ValueError,'already public'):self.run_publish()
  self.assertFalse(any(c[:2]==('release','upload') for c in self.calls))
 def test_upload_mismatch_leaves_draft_unpublished(self):
  self.corrupt=True
  with self.assertRaisesRegex(ValueError,'Uploaded asset mismatch'):self.run_publish()
  self.assertFalse(any(c[:2]==('release','edit') for c in self.calls))
 def test_moved_tag_is_rejected_before_upload(self):
  self.remote_commit='b'*40
  with self.assertRaisesRegex(ValueError,'Tag moved'):self.run_publish()
  self.assertFalse(any(c[:2]==('release','upload') for c in self.calls))
 def test_corrupted_local_assets_do_not_contact_github(self):
  (self.assets/self.names[0]).write_bytes(b'changed')
  with self.assertRaisesRegex(ValueError,'Local checksum mismatch'):self.run_publish()
  self.assertEqual(self.calls,[])
 def test_failed_draft_can_be_retried(self):
  self.existing={'tag_name':self.tag,'draft':True}
  self.run_publish()
  self.assertFalse(any(c[:2]==('release','create') for c in self.calls))
  self.assertTrue(any(c[:2]==('release','edit') for c in self.calls))
 def test_prerelease_is_not_marked_latest(self):
  self.target='0.8.1-beta.1';self.tag='v'+self.target
  self.names[0]='spoofoogle-'+self.target+'.tar.gz'
  (self.assets/self.names[0]).write_bytes(b'prerelease')
  (self.assets/'release.json').write_text(json.dumps({'version':self.target}))
  (self.assets/'SHA256SUMS').write_text(''.join(hashlib.sha256((self.assets/n).read_bytes()).hexdigest()+'  '+n+'\n' for n in self.names[:2]))
  self.run_publish()
  edit=next(c for c in self.calls if c[:2]==('release','edit'))
  self.assertIn('--prerelease=true',edit);self.assertIn('--latest=false',edit)

class ReleaseVersionTests(unittest.TestCase):
 def test_prepare_aligns_versions_and_preserves_dependency_versions(self):
  with tempfile.TemporaryDirectory() as temporary:
   root=Path(temporary);(root/'app/panel').mkdir(parents=True)
   (root/'app/device_manager.py').write_text('# synthetic')
   (root/'app/panel/index.html').write_text('<b id="panel-version">0.8.0</b>')
   (root/'package.json').write_text(json.dumps({'version':'0.8.0','dependencies':{'example':'1.2.3'}}))
   (root/'package-lock.json').write_text(json.dumps({'version':'0.8.0','packages':{'':{'version':'0.8.0'},'node_modules/example':{'version':'1.2.3'}}}))
   result=prepare(root,'0.8.1')
   validate_versions(root,'0.8.1');self.assertFalse(result['published'])
   lock=json.loads((root/'package-lock.json').read_text())
   self.assertEqual(lock['packages']['node_modules/example']['version'],'1.2.3')
   (root/'package.json').write_text('{"version":"0.8.0"}')
   with self.assertRaisesRegex(ValueError,'package.json version mismatch'):validate_versions(root,'0.8.1')
