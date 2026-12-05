from collections import deque
from math import ceil
from threading import Lock
from time import monotonic


class SlidingWindowRateLimiter:

    def __init__(
        self,
        limit=10,
        window_seconds=60,
        clock=monotonic,
        max_keys=10000,
    ):
        if limit < 1 or window_seconds <= 0 or max_keys < 1:
            raise ValueError("Invalid rate limiter configuration.")

        self.limit = limit
        self.window_seconds = window_seconds
        self.clock = clock
        self.max_keys = max_keys

        self._requests = {}
        self._lock = Lock()

    def check(self, key):
        with self._lock:
            now = self.clock()
            cutoff = now - self.window_seconds

            expired = []

            for existing_key, timestamps in self._requests.items():
                while timestamps and timestamps[0] <= cutoff:
                    timestamps.popleft()

                if not timestamps:
                    expired.append(existing_key)

            for existing_key in expired:
                del self._requests[existing_key]

            if key not in self._requests:
                if len(self._requests) >= self.max_keys:
                    return False, ceil(self.window_seconds)

                self._requests[key] = deque()

            timestamps = self._requests[key]

            if len(timestamps) >= self.limit:
                retry_after = max(
                    1,
                    ceil(
                        timestamps[0]
                        + self.window_seconds
                        - now
                    )
                )

                return False, retry_after

            timestamps.append(now)

            return True, 0
