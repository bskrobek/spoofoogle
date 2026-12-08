"""Bounded conversation pairs held only in this process's RAM."""
import math
import threading
import time


class ConversationMemory:
    def __init__(self, max_turns=4, idle_timeout=300, clock=time.monotonic):
        if isinstance(max_turns, bool) or not isinstance(max_turns, int) or max_turns < 1:
            raise ValueError('max_turns must be a positive integer')
        if not math.isfinite(idle_timeout) or idle_timeout <= 0:
            raise ValueError('idle_timeout must be positive and finite')
        self.max_turns, self.idle_timeout, self.clock = max_turns, idle_timeout, clock
        self._pairs, self._last_interaction = [], None
        self._lock = threading.RLock()

    def _expire(self, now):
        if self._last_interaction is not None and now - self._last_interaction >= self.idle_timeout:
            self._pairs.clear()
            self._last_interaction = None

    def messages(self):
        with self._lock:
            self._expire(self.clock())
            return [message for question, response in self._pairs for message in (
                {'role': 'user', 'content': question},
                {'role': 'assistant', 'content': response})]

    def add(self, question, answer):
        if not isinstance(question, str) or not isinstance(answer, str):
            raise ValueError('question and answer must be strings')
        with self._lock:
            now = self.clock()
            self._expire(now)
            self._pairs.append((question, answer))
            del self._pairs[:-self.max_turns]
            self._last_interaction = now

    def clear(self):
        with self._lock:
            self._pairs.clear()
            self._last_interaction = None
