import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from iot_simulator import aquabrain_simulator


class SimulatorOutboxTests(unittest.TestCase):
    def test_api_url_allows_local_http_and_remote_https_only(self):
        aquabrain_simulator.validate_api_url("http://localhost:8000/api/iot/measurements")
        aquabrain_simulator.validate_api_url("https://api.example.com/api/iot/measurements")
        with self.assertRaises(SystemExit):
            aquabrain_simulator.validate_api_url("http://api.example.com/api/iot/measurements")

    def test_failed_send_is_retained_and_successful_retry_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            queue_file = Path(directory) / "outbox.sqlite3"
            reading = {"variable": "ph", "value": 6.1}
            with patch.object(aquabrain_simulator, "QUEUE_FILE", queue_file):
                aquabrain_simulator.queue_readings([reading])
                with patch.object(aquabrain_simulator, "send", return_value=False):
                    aquabrain_simulator.flush_queue()
                with closing(sqlite3.connect(queue_file)) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 1)

                with patch.object(aquabrain_simulator, "send", return_value=True):
                    aquabrain_simulator.flush_queue()
                with closing(sqlite3.connect(queue_file)) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
