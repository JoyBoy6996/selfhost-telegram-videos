from telegram_library.monitor import Monitor

def test_monitor_reports_counter_and_nonnegative_rate():
    monitor = Monitor()
    first = monitor.sample({"bytes_sent": 1024})
    assert first["bytesSent"] == 1024
    assert first["cpuPercent"] is None
    second = monitor.sample({"bytes_sent": 2048})
    assert second["bytesSent"] == 2048
    assert second["bytesPerSecond"] >= 0
    assert second["cpuPercent"] >= 0
