"""Correlated output frames for one private agent request."""
import base64
from voice_agent_budget import VoiceTurnCancelled

class Output:
    def __init__(self,send,request_id,cancel_event=None):
        self.send=send;self.request_id=request_id;self.cancel_event=cancel_event
    def cancelled(self):return self.cancel_event is not None and self.cancel_event.is_set()
    def sendall(self,frame):
        if self.cancelled():raise VoiceTurnCancelled()
        self.send({'type':'frame','request_id':self.request_id,'data':base64.b64encode(frame).decode('ascii')})
    def end_conversation(self):
        if self.cancelled():raise VoiceTurnCancelled()
        self.send({'type':'end_conversation','request_id':self.request_id})
