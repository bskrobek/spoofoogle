import json,socket,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock
from transport_lifecycle import Connections

class TransportLifecycleTests(unittest.TestCase):
 def test_voice_readiness_requires_submitted_output_not_silent_control(self):
  from privacy import metric
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)/'app';root.mkdir();path=root.parent/'runtime/voice_delivery.json'
   metric(root,'native',{'started':time.time(),'delivery':'quiet_end','terminal_submitted':True})
   self.assertFalse(path.exists())
   metric(root,'native',{'started':time.time(),'delivery':'submitted','terminal_submitted':False})
   self.assertFalse(path.exists())
   metric(root,'native',{'started':time.time(),'delivery':'submitted','terminal_submitted':True})
   self.assertTrue(json.loads(path.read_text())['submitted'])
   metric(root,'native',{'started':time.time(),'delivery':'quiet_end'})
   self.assertTrue(json.loads(path.read_text())['submitted'])
   metric(root,'native',{'started':time.time(),'delivery':'pending','error_type':'OSError'})
   self.assertFalse(json.loads(path.read_text())['submitted'])
 def test_shutdown_delivers_eof_to_existing_peer(self):
  local,peer=socket.socketpair();self.addCleanup(local.close);self.addCleanup(peer.close)
  peer.settimeout(.5);connections=Connections();connections.add(local)
  connections.close();connections.close()
  self.assertEqual(peer.recv(1),b'')

 def test_tls_replacement_is_closed_instead_of_detached_socket(self):
  raw,tls=Mock(),Mock();connections=Connections();connections.add(raw)
  connections.add(tls,previous=raw);connections.close()
  raw.shutdown.assert_not_called();tls.shutdown.assert_called_once_with(socket.SHUT_RDWR)

 def test_accept_racing_with_shutdown_does_not_leave_live_socket(self):
  connections=Connections();connections.close()
  local,peer=socket.socketpair();self.addCleanup(local.close);self.addCleanup(peer.close)
  peer.settimeout(.5);connections.add(local)
  self.assertEqual(peer.recv(1),b'')

 def test_closed_connection_does_not_prevent_other_shutdowns(self):
  broken,other=Mock(),Mock();broken.shutdown.side_effect=OSError('closed')
  connections=Connections();connections.add(broken);connections.add(other);connections.close()
  broken.close.assert_called_once();other.shutdown.assert_called_once()
