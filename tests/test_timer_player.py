import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from timer_player import TimerPlayer
class ReceiverReuseTests(unittest.TestCase):
 def test_ready_receiver_is_not_launched_again(self):
  player=TimerPlayer.__new__(TimerPlayer);player.target=Mock();player.target.status=SimpleNamespace(app_id='CC1AD845')
  player.ensure_receiver();player.target.start_app.assert_not_called()
 def test_other_receiver_requires_launch(self):
  player=TimerPlayer.__new__(TimerPlayer);player.target=Mock();player.target.status=SimpleNamespace(app_id='OTHER')
  player.ensure_receiver();player.target.start_app.assert_called_once_with('CC1AD845',timeout=12)

 def test_prewarm_only_connects_and_does_not_launch_or_play(self):
  player=TimerPlayer.__new__(TimerPlayer);player.connect=Mock();player.target=Mock()
  import threading
  from unittest.mock import patch
  with patch('timer_player.threading.Thread',side_effect=lambda target,**kwargs:SimpleNamespace(start=target)):
   player.warm()
  player.connect.assert_called_once();player.target.start_app.assert_not_called();player.target.media_controller.play_media.assert_not_called()
