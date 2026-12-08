import unittest
from speaker_music_binding import select_music_player

class BindingTests(unittest.TestCase):
    def row(self,entity='media_player.player',uid='12345678-1234-1234-1234-123456789abc',platform='music_assistant',disabled=None):
        return {'name':'Same name','entities':[{'entity_id':entity,'unique_id':uid,'platform':platform,'config_entry_id':'entry','disabled_by':disabled}]}
    def test_exact_identity_ignores_names(self):
        mapping=select_music_player([self.row(),self.row('media_player.other','different')],'12345678123412341234123456789abc')
        self.assertEqual(mapping['music_assistant_entity_id'],'media_player.player')
    def test_never_guesses_suffix_or_name(self):
        self.assertIsNone(select_music_player([self.row('media_player.cast_2','different')],'missing'))
    def test_ambiguous_identity_rejected(self):
        with self.assertRaises(ValueError):select_music_player([self.row(),self.row('media_player.duplicate')],'12345678123412341234123456789abc')
    def test_disabled_and_dashboard_players_ignored(self):
        ident='12345678-1234-1234-1234-123456789abc'
        self.assertIsNone(select_music_player([self.row(disabled='user'),self.row('media_player.dashboard','dashboard:chromecast_'+ident)],ident))
