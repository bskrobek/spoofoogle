"""Close owned sockets before removing interception, including TLS handshakes."""
import socket,threading

class Connections:
 def __init__(self):self.lock=threading.Lock();self.sockets=set();self.closing=False
 @staticmethod
 def shutdown(connection):
  try:connection.shutdown(socket.SHUT_RDWR)
  except OSError:pass
  try:connection.close()
  except OSError:pass
 def add(self,connection,previous=None):
  with self.lock:
   if previous is not None:self.sockets.discard(previous)
   closing=self.closing
   if not closing:self.sockets.add(connection)
  if closing:self.shutdown(connection)
 def discard(self,connection):
  with self.lock:self.sockets.discard(connection)
 def close(self):
  with self.lock:
   self.closing=True;connections=list(self.sockets);self.sockets.clear()
  for connection in connections:self.shutdown(connection)
