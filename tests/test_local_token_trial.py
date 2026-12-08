from pathlib import Path
import tempfile
import unittest
from local_token_trial import encode,make_local,prepare,install
from s3_offline import fields
from owned_oauth_data import save,load


class LocalTokenTests(unittest.TestCase):
    def test_only_token_strings_change_and_restore_is_exact(self):
        nested=encode([(1,0,123456789),(2,2,b'synthetic-original-value'*14),(3,0,3599),(5,2,b'scope')])
        original=encode([(1,2,nested),(1,2,nested),(9,0,42)])
        changed,count=make_local(original)
        self.assertEqual(count,2)
        for old,new in zip(fields(original),fields(changed)):
            if old[:2]==(1,2):
                old_fields,new_fields=fields(old[2]),fields(new[2])
                for previous,current in zip(old_fields,new_fields):
                    if previous[:2]==(2,2):
                        self.assertNotEqual(previous[2],current[2])
                        self.assertEqual(len(previous[2]),len(current[2]))
                    else:
                        self.assertEqual(previous,current)
            else:
                self.assertEqual(old,new)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            trial=root/'trial'
            save(root,original,{'content-type':'application/octet-stream'})
            prepare(root,trial)
            self.assertEqual(load(root).body,original)
            install(trial/'candidate',root)
            self.assertNotEqual(load(root).body,original)
            install(trial/'original',root)
            self.assertEqual(load(root).body,original)

    def test_unknown_shape_is_rejected(self):
        with self.assertRaises(ValueError): make_local(encode([(1,2,encode([(3,0,3599)]))]))
