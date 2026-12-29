"""Giới hạn số câu hỏi mỗi phút cho từng user.

Đếm trong bộ nhớ của một tiến trình: đủ cho một instance uvicorn. Chạy nhiều instance thì cần Redis.
"""

import time
from collections import defaultdict, deque
from threading import Lock

WINDOW_SECONDS = 60


class RateLimiter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._hits: dict[int, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def retry_after(self, key: int, limit: int) -> int:
        """Trả về 0 nếu được phép (và tính một lượt), ngược lại là số giây cần chờ."""
        with self._lock:
            now = self._clock()
            hits = self._hits[key]
            while hits and now - hits[0] >= WINDOW_SECONDS:
                hits.popleft()
            if len(hits) >= limit:
                return int(WINDOW_SECONDS - (now - hits[0])) + 1
            hits.append(now)
            return 0


query_limiter = RateLimiter()
