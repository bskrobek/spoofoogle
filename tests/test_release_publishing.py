import copy,hashlib,json,shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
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
  (self.assets/self.names[0]).write_bytes(b'synthetic archive\x00\xff')
  (self.assets/'release.json').write_text(json.dumps({'version':self.target}))
  self.checksums();self.calls=[];self.existing=None;self.corrupt=False;self.remote_commit=self.commit;self.annotated=False;self.move_after_download=False;self.change_assets_after_download=False;self.downloads=0;self.bad_metadata=False
 def checksums(self):
  (self.assets/'SHA256SUMS').write_text(''.join(hashlib.sha256((self.assets/n).read_bytes()).hexdigest()+'  '+n+'\n' for n in self.names[:2]))
 def draft(self):return {'id':41,'tag_name':self.tag,'draft':True,'prerelease':False,'assets':[]}
 def uploaded(self):return [{'id':100+i,'name':name,'state':'uploaded','size':(self.assets/name).stat().st_size} for i,name in enumerate(self.names)]
 def fake_gh(self,*args,output=None):
  self.calls.append(args)
  if args[0]=='api':
   path=next(value for value in args if value.startswith('repos/'))
   method=args[args.index('--method')+1] if '--method' in args else 'GET'
   if '/git/ref/' in path:
    sha='b'*40 if self.move_after_download and self.downloads else self.remote_commit
    return json.dumps({'object':{'type':'tag' if self.annotated else 'commit','sha':'c'*40 if self.annotated else sha}})
   if '/git/tags/' in path:return json.dumps({'object':{'type':'commit','sha':self.remote_commit}})
   if '/releases?' in path:return json.dumps([[self.existing] if self.existing else []])
   if path.endswith('/releases') and method=='POST':
    self.existing=self.draft();return json.dumps(self.existing)
   if '/releases/tags/' in path:raise RuntimeError('HTTP 404: draft is not a published release')
   if '/releases/assets/' in path:
    self.assertIn('Accept: application/octet-stream',args);self.assertIsNotNone(output)
    asset_id=int(path.rsplit('/',1)[1]);name=next(item['name'] for item in self.existing['assets'] if item['id']==asset_id)
    output.write(b'changed' if self.corrupt else (self.assets/name).read_bytes());self.downloads+=1;return None
   if path.endswith('/releases/41'):
    if method=='PATCH':
     self.assertIn('draft=false',args);self.existing['draft']=False;self.existing['prerelease']='prerelease=true' in args
    result=copy.deepcopy(self.existing)
    if self.change_assets_after_download and self.downloads:result['assets'][0]['id']+=1000
    return json.dumps(result)
   raise AssertionError('Unexpected API route: '+method+' '+path)
  if args[:2]==('release','upload'):
   self.existing['assets']=self.uploaded()
   if self.bad_metadata:self.existing['assets'][0]['size']+=1
   return ''
  raise AssertionError('Unexpected GitHub CLI operation')
 def run_publish(self):
  with patch.object(publisher,'gh',side_effect=self.fake_gh):return publisher.publish('example/project',self.tag,self.commit,self.assets)
 def patched(self):return any('--method' in call and call[call.index('--method')+1]=='PATCH' for call in self.calls)
 def created(self):return any('--method' in call and call[call.index('--method')+1]=='POST' for call in self.calls)
 def test_publish_only_after_uploaded_bytes_verified_using_release_and_asset_ids(self):
  result=self.run_publish();self.assertTrue(result['published']);self.assertEqual(result['release_id'],41);self.assertEqual(self.downloads,3)
  upload=next(i for i,call in enumerate(self.calls) if call[:2]==('release','upload'))
  downloads=[i for i,call in enumerate(self.calls) if any('/releases/assets/' in value for value in call)]
  publish=next(i for i,call in enumerate(self.calls) if 'PATCH' in call)
  self.assertLess(upload,min(downloads));self.assertLess(max(downloads),publish)
  self.assertFalse(any('/releases/tags/' in value for call in self.calls for value in call))
  patch_call=self.calls[publish];self.assertIn('prerelease=false',patch_call);self.assertIn('make_latest=true',patch_call)
 def test_public_release_is_never_overwritten(self):
  self.existing={**self.draft(),'draft':False}
  with self.assertRaisesRegex(ValueError,'already public'):self.run_publish()
  self.assertFalse(any(call[:2]==('release','upload') for call in self.calls));self.assertFalse(self.patched())
 def test_upload_mismatch_leaves_draft_unpublished(self):
  self.corrupt=True
  with self.assertRaisesRegex(ValueError,'Uploaded asset mismatch'):self.run_publish()
  self.assertFalse(self.patched());self.assertTrue(self.existing['draft'])
 def test_moved_tag_is_rejected_before_upload(self):
  self.remote_commit='b'*40
  with self.assertRaisesRegex(ValueError,'Tag moved'):self.run_publish()
  self.assertFalse(self.created());self.assertFalse(any(call[:2]==('release','upload') for call in self.calls))
 def test_corrupted_local_assets_do_not_contact_github(self):
  (self.assets/self.names[0]).write_bytes(b'changed')
  with self.assertRaisesRegex(ValueError,'Local checksum mismatch'):self.run_publish()
  self.assertEqual(self.calls,[])
 def test_failed_draft_can_be_retried_without_recreating_release(self):
  self.existing=self.draft();self.existing['assets']=self.uploaded()[:1]
  self.assertTrue(self.run_publish()['published']);self.assertFalse(self.created());self.assertEqual(self.downloads,3)
 def test_prerelease_is_not_marked_latest(self):
  self.target='0.8.1-beta.1';self.tag='v'+self.target;self.names[0]='spoofoogle-'+self.target+'.tar.gz'
  (self.assets/self.names[0]).write_bytes(b'prerelease');(self.assets/'release.json').write_text(json.dumps({'version':self.target}));self.checksums()
  self.run_publish();edit=next(call for call in self.calls if 'PATCH' in call)
  self.assertIn('prerelease=true',edit);self.assertIn('make_latest=false',edit)
 def test_annotated_tag_is_resolved_without_changing_it(self):
  self.annotated=True;self.assertTrue(self.run_publish()['published'])
  self.assertTrue(any('/git/tags/' in value for call in self.calls for value in call))
  self.assertFalse(any('/git/' in value and ('POST' in call or 'PATCH' in call) for call in self.calls for value in call))
 def test_tag_moving_during_download_blocks_publication(self):
  self.move_after_download=True
  with self.assertRaisesRegex(ValueError,'Tag moved'):self.run_publish()
  self.assertFalse(self.patched())
 def test_changed_draft_asset_ids_after_download_block_publication(self):
  self.change_assets_after_download=True
  with self.assertRaisesRegex(ValueError,'Draft assets changed'):self.run_publish()
  self.assertFalse(self.patched())
 def test_unexpected_existing_draft_assets_are_not_overwritten(self):
  self.existing=self.draft();self.existing['assets']=[{'name':'unrelated.txt'}]
  with self.assertRaisesRegex(ValueError,'unexpected assets'):self.run_publish()
  self.assertFalse(any(call[:2]==('release','upload') for call in self.calls))
 def test_invalid_upload_metadata_blocks_download_and_publication(self):
  self.bad_metadata=True
  with self.assertRaisesRegex(ValueError,'asset metadata'):self.run_publish()
  self.assertEqual(self.downloads,0);self.assertFalse(self.patched())
 def test_creation_uses_exact_tag_commit_and_draft_flag(self):
  self.run_publish();create=next(call for call in self.calls if 'POST' in call)
  for value in ('tag_name='+self.tag,'target_commitish='+self.commit,'draft=true'):self.assertIn(value,create)

class PublisherCommandTests(unittest.TestCase):
 def test_binary_download_stream_is_not_decoded_as_text(self):
  with tempfile.TemporaryFile() as output,patch.object(publisher.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=None,stderr=b'')) as run:
   publisher.gh('api','repos/example/project/releases/assets/5','-H','Accept: application/octet-stream',output=output)
   self.assertIs(run.call_args.kwargs['stdout'],output);self.assertFalse(run.call_args.kwargs['text'])
 def test_cli_failure_reports_http_status_without_raw_secrets(self):
  result=SimpleNamespace(returncode=1,stdout='',stderr='gh: Not Found (HTTP 404) synthetic-private-token')
  with patch.object(publisher.subprocess,'run',return_value=result),self.assertRaises(RuntimeError) as raised:publisher.gh('api','repos/example/project/releases/41')
  self.assertIn('HTTP 404',str(raised.exception));self.assertNotIn('synthetic-private-token',str(raised.exception))
 def test_workflow_uses_tested_dispatch_publisher_but_builds_tagged_payload(self):
  text=(Path(__file__).resolve().parents[1]/'.github/workflows/release.yml').read_text(encoding='utf-8')
  publish=text.split('\n  publish:\n',1)[1];build=text.split('\n  build:\n',1)[1].split('\n  publish:\n',1)[0]
  self.assertIn('ref: ${{ github.sha }}',publish);self.assertNotIn('ref: ${{ needs.resolve.outputs.commit }}',publish)
  self.assertIn('publisher_tests',publish);self.assertIn('ref: ${{ needs.resolve.outputs.commit }}',build)
  self.assertIn('Test the publisher from this workflow commit',text)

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
