import unittest
from unittest.mock import patch
from datetime import datetime
from zoneinfo import ZoneInfo

from app import full_backup_scheduler as scheduler


class TestBackupScheduler(unittest.TestCase):

    @patch.object(scheduler, "main", side_effect=[1, 0])
    @patch.object(
        scheduler.time,
        "sleep",
        side_effect=[None, KeyboardInterrupt()]
    )
    def test_worker_survives_failed_backup(self, sleep, backup):
        with self.assertRaises(KeyboardInterrupt):
            scheduler.run_scheduler()

        self.assertEqual(backup.call_count, 2)
        self.assertEqual(sleep.call_count, 2)

    def test_next_backup_before_3am(self):
        now = datetime(
            2026, 12, 29, 2, 0,
            tzinfo=ZoneInfo("Asia/Jerusalem")
        )
        self.assertEqual(
            scheduler.seconds_until_backup(now), 3600
        )

    def test_next_backup_after_3am(self):
        now = datetime(
            2026, 12, 29, 4, 0,
            tzinfo=ZoneInfo("Asia/Jerusalem")
        )
        self.assertEqual(
            scheduler.seconds_until_backup(now), 23 * 3600
        )


if __name__ == "__main__":
    unittest.main()
