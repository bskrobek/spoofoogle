"""Bound voice latency without replaying an action after ambiguous timeout."""
import functools,logging,queue,threading,time
from contextlib import contextmanager

VOICE_BUDGET_SECONDS=18
_context=threading.local()

class VoiceTurnCancelled(Exception):
    """The originating speaker stream disappeared; never replay its action."""

@contextmanager
def cancellation_scope(check):
    previous=getattr(_context,'cancel_check',None)
    _context.cancel_check=check if callable(check) else None
    try:yield
    finally:_context.cancel_check=previous

def check_cancelled():
    check=getattr(_context,'cancel_check',None)
    if check is not None and check():raise VoiceTurnCancelled()

def current_cancellation():return getattr(_context,'cancel_check',None)

def _stop(context):
    with context['lock']:
        context['cancelled'].set();session=context['session']
    if session is not None:
        try:session.close()
        except Exception:logging.warning('[voice-budget] session close failed')

def attach_session(session):
    context=getattr(_context,'call',None)
    if context is None:return
    with context['lock']:
        if context['cancelled'].is_set():raise TimeoutError('Voice budget exceeded before dispatch')
        context['session']=session

def bounded_voice_answer(function=None,*,root=None):
    if function is None:return lambda target:bounded_voice_answer(target,root=root)
    def timeout_message():
        from pathlib import Path
        from speech_system_messages import message
        return message(root() if callable(root) else root or Path(__file__).parent,
            'Odpowiedź trwała zbyt długo. Sprawdź stan urządzenia przed ponowieniem.')
    @functools.wraps(function)
    def answer(*args,**kwargs):
        check_cancelled()
        external_cancel=getattr(_context,'cancel_check',None)
        result=queue.Queue(maxsize=1)
        context={'lock':threading.Lock(),'cancelled':threading.Event(),'session':None}
        def run():
            _context.call=context
            try:
                with cancellation_scope(external_cancel):
                    check_cancelled()
                    result.put((True,function(*args,**kwargs)))
            except Exception as error:result.put((False,error))
            finally:_context.call=None
        threading.Thread(target=run,name='voice-agent-turn',daemon=True).start()
        deadline=time.monotonic()+VOICE_BUDGET_SECONDS
        try:
            while True:
                try:check_cancelled()
                except VoiceTurnCancelled:
                    _stop(context)
                    raise
                remaining=deadline-time.monotonic()
                if remaining<=0:raise queue.Empty()
                try:ok,value=result.get(timeout=min(.05,remaining))
                except queue.Empty:continue
                try:check_cancelled()
                except VoiceTurnCancelled:
                    _stop(context)
                    raise
                break
        except queue.Empty:
            _stop(context)
            logging.warning('[voice-budget] deadline exceeded limit_seconds=%s; no replay',VOICE_BUDGET_SECONDS)
            return timeout_message()
        if not ok:
            if isinstance(value,TimeoutError):
                return timeout_message()
            raise value
        return value
    return answer
