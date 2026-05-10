import asyncio
import threading
import time


class FanartRateLimiter:
    """Fanart API 速率限制器，线程安全"""

    def __init__(self, rate: float = 1.0):
        if rate <= 0:
            raise ValueError(f"Rate must be positive, got {rate}")
        self._min_interval = 1.0 / rate
        self._last_time = 0.0
        self._lock = threading.Lock()

    async def acquire(self):
        """异步获取访问许可"""
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._acquire)

    def acquire_sync(self):
        """同步获取访问许可"""
        self._acquire()

    def _acquire(self):
        """获取访问许可的实现（线程安全）"""
        with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last_time)
            if wait > 0:
                time.sleep(wait)
            self._last_time = time.monotonic()
