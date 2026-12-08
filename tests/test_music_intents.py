import unittest
from music_intents import artist_request
from local_music import folded
from speech_preferences import validate

class MusicIntentTests(unittest.TestCase):
    def test_supported_locales(self):
        for language,text in [('pl','Uruchom Iron Maiden na tym głośniku'),('en','Play Iron Maiden on this speaker'),('de','Spiele Iron Maiden auf diesem Lautsprecher')]:
            self.assertEqual(artist_request(text,language),'Iron Maiden')
    def test_no_implicit_polish_fallback(self):
        self.assertIsNone(artist_request('Uruchom Iron Maiden na tym głośniku','en'))
        self.assertIsNone(artist_request('Uruchom Iron Maiden na tym głośniku','fr'))
    def test_removed_hacks(self):
        for text in ['Goruchom Iron Maiden na ten kosznik','Uruchom Iron Maiden na ten gośniku']:
            self.assertIsNone(artist_request(text,'pl'))
    def test_alias_is_explicit_and_full_utterance_only(self):
        aliases={'my personal command':'Play Iron Maiden on this speaker'}
        self.assertIsNone(artist_request('my personal command','en'))
        self.assertEqual(artist_request('my personal command','en',aliases),'Iron Maiden')
        self.assertIsNone(artist_request('extra my personal command','en',aliases))
    def test_external_target_not_accepted(self):
        self.assertIsNone(artist_request('Play Iron Maiden on the example speaker','en'))
    def test_unicode_artist_names_remain_distinct(self):
        self.assertNotEqual(folded('東京事変'),folded('椎名林檎'))
        self.assertEqual(artist_request('Play 東京事変 on this speaker','en'),'東京事変')
    def test_defaults_have_no_user_aliases(self):
        self.assertEqual(validate({})['music_aliases'],{})
        with self.assertRaises(ValueError):validate({'music_aliases':{'a':'b','A':'c'}})
