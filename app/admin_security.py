"""Bounded, thread-safe failed-login throttling for the single-worker runtime."""
from collections import deque
import hmac
import ipaddress
import math
import secrets
import threading
import time


class AdminLoginLimiter:
    def __init__(self, *, limit=5, window=60, capacity=4096, clock=time.monotonic):
        if limit < 1 or window <= 0 or capacity < 1:
            raise ValueError('Positive login limiter bounds are required')
        self.limit=limit
        self.window=window
        self.capacity=capacity
        self.clock=clock
        self._salt=secrets.token_bytes(32)
        self._failures={}
        self._lock=threading.Lock()

    def attempt(self, source, valid):
        """Return retry seconds when blocked; otherwise record only a failure.

        A blocked source cannot bypass the limit with a different username or
        correct credentials. Existing failures expire instead of being cleared
        by successful requests. At capacity, refuse new sources until expiry;
        never evict an active source and silently reset its failure allowance.
        """
        key=hmac.digest(self._salt,str(source).encode(),'sha256')
        with self._lock:
            now=self.clock()
            for identity, failures in list(self._failures.items()):
                while failures and failures[0]<=now-self.window:
                    failures.popleft()
                if not failures:del self._failures[identity]
            failures=self._failures.get(key)
            if failures is not None and len(failures)>=self.limit:
                return max(1,math.ceil(failures[0]+self.window-now))
            if failures is None:
                if len(self._failures)>=self.capacity:
                    expires=min(values[0] for values in self._failures.values())+self.window
                    return max(1,math.ceil(expires-now))
                if valid:return 0
                failures=deque()
                self._failures[key]=failures
            if not valid:failures.append(now)
            return 0


def validate_forwarded_allow_ips(value):
    """Only exact proxy IPs; wildcard/CIDR trust would permit header spoofing."""
    if not value.strip():return
    try:
        for address in value.split(','):
            ipaddress.ip_address(address.strip())
    except ValueError:
        raise RuntimeError('FORWARDED_ALLOW_IPS must contain exact trusted proxy IP addresses; wildcard and network ranges are forbidden') from None
