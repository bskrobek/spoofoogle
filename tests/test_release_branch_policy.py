"""Use a disposable local Git history to verify release provenance."""
import subprocess,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from resolve_release_tag import resolve

class ReleaseBranchPolicyTests(unittest.TestCase):
 def setUp(self):
  temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup);self.root=Path(temporary.name)
  self.git('init');self.git('config','user.name','Source tests');self.git('config','user.email','source-tests@example.invalid')
  self.git('checkout','-b','main');self.git('commit','--allow-empty','-m','Initial source')
  self.first=self.git('rev-parse','HEAD');self.git('update-ref','refs/remotes/origin/main',self.first)
 def git(self,*args):
  return subprocess.run(['git',*args],cwd=self.root,capture_output=True,text=True,check=True).stdout.strip()
 def test_lightweight_and_annotated_tags_on_main_are_accepted(self):
  self.git('tag','v0.8.1');self.git('tag','-a','v0.8.2-beta.1','-m','Synthetic prerelease')
  for tag in ('v0.8.1','v0.8.2-beta.1'):self.assertEqual(resolve(self.root,tag,'refs/heads/main'),self.first)
 def test_unmerged_development_tag_is_rejected(self):
  self.git('checkout','-b','develop');self.git('commit','--allow-empty','-m','Unreleased change');self.git('tag','v0.8.2')
  with self.assertRaisesRegex(ValueError,'origin/main'):resolve(self.root,'v0.8.2','refs/heads/main')
 def test_tag_is_accepted_after_its_commit_reaches_main(self):
  self.git('checkout','-b','develop');self.git('commit','--allow-empty','-m','Reviewed change');commit=self.git('rev-parse','HEAD');self.git('tag','v0.8.2')
  self.git('checkout','main');self.git('merge','--ff-only','develop');self.git('update-ref','refs/remotes/origin/main',commit)
  self.assertEqual(resolve(self.root,'v0.8.2','refs/heads/main'),commit)
 def test_missing_and_invalid_tags_and_wrong_workflow_branch_are_rejected(self):
  for tag,ref in [('v0.8.9','refs/heads/main'),('not-a-version','refs/heads/main'),('v0.8.1','refs/heads/develop'),('v0.8.1','refs/tags/v0.8.1')]:
   with self.subTest(tag=tag,ref=ref),self.assertRaises(ValueError):resolve(self.root,tag,ref)
 def test_older_release_on_main_is_still_accepted(self):
  self.git('tag','v0.8.1');self.git('commit','--allow-empty','-m','Next approved change');self.git('update-ref','refs/remotes/origin/main',self.git('rev-parse','HEAD'))
  self.assertEqual(resolve(self.root,'v0.8.1','refs/heads/main'),self.first)
