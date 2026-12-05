"""Lightweight process and Linux container resource sampling."""
from pathlib import Path
import time


def read_int(path):
    try:
        return int(Path(path).read_text().strip())
    except (OSError, ValueError):
        return None


class Monitor:
    def __init__(self):
        self.previous = None

    def sample(self, counters):
        now, cpu = time.monotonic(), time.process_time()
        sent = counters.get("bytes_sent", 0)
        cpu_percent = rate = None
        if self.previous:
            old, old_cpu, old_sent = self.previous
            elapsed = now - old
            if elapsed > 0:
                cpu_percent = round(100 * (cpu - old_cpu) / elapsed, 2)
                rate = round(max(0, sent - old_sent) / elapsed)
        self.previous = now, cpu, sent
        rss = None
        try:
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) * 1024
                    break
        except (OSError, ValueError, IndexError):
            pass
        used = read_int("/sys/fs/cgroup/memory.current")
        limit = read_int("/sys/fs/cgroup/memory.max")
        if used is None:
            used = read_int("/sys/fs/cgroup/memory/memory.usage_in_bytes")
            limit = read_int("/sys/fs/cgroup/memory/memory.limit_in_bytes")
        if limit is not None and (limit <= 0 or limit >= 2**60):
            limit = None
        return dict(rssBytes=rss, containerMemoryBytes=used, containerMemoryLimit=limit,
                    cpuPercent=cpu_percent, bytesSent=sent, bytesPerSecond=rate)
