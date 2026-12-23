import unittest
from unittest.mock import patch,Mock
import local_music as music

class LocalMusicTests(unittest.TestCase):
    def test_explicit_target_required(self):
        self.assertEqual(music.artist_request('Uruchom Iron Maiden na tym głośniku'),'Iron Maiden')
        self.assertIsNone(music.artist_request('Uruchom Iron Maiden na Onkyo'))
        self.assertIsNone(music.artist_request('Goruchom Iron Maiden na ten kosznik'))
        self.assertIsNone(music.artist_request('Uruchom Iron Maiden na innym głośniku'))
        self.assertIsNone(music.artist_request('Wyłącz światła'))
    def run_handle(self,side_effect):
        with patch.object(music,'device',return_value={'music_assistant_entity_id':'media_player.source','music_assistant_config_entry_id':'entry'}),patch.object(music,'Client',return_value=Mock()),patch.object(music,'unpack',side_effect=side_effect),patch.object(music,'metric'):
            return music.handle('Uruchom Iron Maiden na tym głośniku','unused')
    def test_only_exact_artist_can_play(self):
        result=self.run_handle([{}, {'service_response':{'artists':[{'name':'Other Artist','uri':'library://artist/1'}]}}])
        self.assertIsNone(result)
    def test_success_requires_playing(self):
        result=self.run_handle([{}, {'service_response':{'artists':[{'name':'Iron Maiden','uri':'library://artist/1'}]}},{'success':True},{'state':'playing'}])
        self.assertEqual(result,'Odtwarzam Iron Maiden.')
    def test_failure_after_play_never_falls_back(self):
        result=self.run_handle([{}, {'service_response':{'artists':[{'name':'Iron Maiden','uri':'library://artist/1'}]}},TimeoutError()])
        self.assertIsInstance(result,str);self.assertIn('Sprawdź',result)
    def test_buffering_is_not_confirmation(self):
        result=self.run_handle([{}, {'service_response':{'artists':[{'name':'Iron Maiden','uri':'library://artist/1'}]}},{'success':True},{'state':'buffering'}])
        self.assertIn('nie potwierdził',result)

    def test_auto_music_uses_available_catalog_or_english_fallback(self):
        import local_voice_commands
        for code,expected in [('de','de'),('fr','fr'),('es','es'),('it','it'),('nl','nl'),('tr','tr'),('sv','en')]:
            with self.subTest(code=code),patch.object(music,'load_speech',return_value={'music_language':'auto','music_aliases':{}}),patch.object(local_voice_commands,'for_root',return_value={'base_language':code}),patch.object(music,'control_request',return_value=None) as control,patch.object(music,'artist_request',return_value=None) as artist:
                self.assertIsNone(music.handle('not a music command','unused'))
                control.assert_called_once_with('not a music command',expected,{})
                artist.assert_called_once_with('not a music command',expected,{})
