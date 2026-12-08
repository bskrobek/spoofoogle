import unittest
from unittest.mock import Mock,patch
from h2.connection import H2Connection
from h2.config import H2Configuration
from device_test_worker import submit_fixed_response
from s3_offline import OfflineS3,_vi,_grpc
from cast_offline_reference_sender import canonical_frame

class DeviceTestSessionTests(unittest.TestCase):
 def test_response_metadata_supports_automatic_test_completion(self):
  output=Mock()
  with patch('native_s3_speaker.send_audio',return_value={'duration':1.5}):
   self.assertEqual(submit_fixed_response(output,7,'synthetic.wav'),{'duration':1.5})
 def test_end_is_requested_before_playback_and_only_once(self):
  output=Mock();order=[]
  output.end_conversation.side_effect=lambda:order.append('end')
  with patch('native_s3_speaker.send_audio',side_effect=lambda *a,**k:order.append('audio')) as audio:
   submit_fixed_response(output,7,'synthetic.wav')
  self.assertEqual(order,['end','audio'])
  output.end_conversation.assert_called_once()
  audio.assert_called_once_with(output,7,'synthetic.wav',text='Test głośnika działa.')
 def test_missing_end_support_sends_no_audio(self):
  with patch('native_s3_speaker.send_audio') as audio:
   with self.assertRaises(ValueError):submit_fixed_response(object(),7,'synthetic.wav')
  audio.assert_not_called()
 def test_one_shot_gen2_closes_followup_without_callback_and_accepts_new_wake(self):
  from speech_preferences import DEFAULTS
  calls=[]
  def fake_audio(output,stream,*args,**kwargs):
   output.sendall(canonical_frame(0,stream,_grpc(b'\x08\x01')))
   output.sendall(canonical_frame(1,stream,flags=5))
  def callback(request,output,stream,sequence):
   calls.append(stream);submit_fixed_response(output,stream,'synthetic.wav')
  with patch('s3_offline.load_speech_preferences',return_value=DEFAULTS.copy()),patch('native_s3_speaker.send_audio',side_effect=fake_audio):
   server=OfflineS3(b'',callback,clock=lambda:100.,start_worker=lambda f:f())
   client=H2Connection(config=H2Configuration(client_side=True,header_encoding='utf-8'))
   client.initiate_connection();server.receive_local(client.data_to_send())
   def field(number,value=b''):return _vi((number<<3)|2)+_vi(len(value))+value
   def send(stream,wake):
    client.send_headers(stream,[(':method','POST'),(':scheme','https'),(':authority','local'),(':path','/s3')])
    client.send_data(stream,_grpc(field(116159442)))
    if wake:client.send_data(stream,_grpc(field(62724734)))
    client.send_data(stream,_grpc(field(293101,b'\x0a\x01x')))
    server.receive_local(client.data_to_send())
   send(1,True);server.finish(1,'test');server.tick();client.receive_data(server.local.data_to_send())
   self.assertTrue(server.conversation_ended)
   send(3,False);server.tick();client.receive_data(server.local.data_to_send())
   self.assertTrue(server.turns[3].closing);self.assertEqual(calls,[1])
   send(5,True);server.finish(5,'test');server.tick()
   self.assertEqual(calls,[1,5]);self.assertTrue(server.conversation_ended)
if __name__=='__main__':unittest.main()
