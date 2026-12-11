import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import types

# Load the pure-Python modules without importing Home Assistant's integration entry point.
package = types.ModuleType("_digest_schedule_tests")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "log_error_digest")]
sys.modules[package.__name__] = package
from _digest_schedule_tests.notification_settings import DEFAULT_HOURLY_THRESHOLD, migrate_settings
from _digest_schedule_tests.schedule import ScheduledState, daily_message, hourly_message, ErrorDigestState


def ts(hour, minute=0, day=5):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def event(message="test failure", level="ERROR"):
    return {"level": level, "name": "example", "source": "example.py:1", "message": message}


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.state = ScheduledState(None, "Europe/Brussels")

    def test_strict_threshold_and_independent_daily(self):
        for _ in range(5):
            self.state.observe(event(), ts(10, 15))
        self.state.observe(event("single"), ts(10, 15))
        self.assertFalse(self.state.due("hourly", ts(10, 59)))
        key, bucket = self.state.due("hourly", ts(11, 1))[0]
        self.assertFalse(self.state.escalated(bucket, 5))
        self.state.observe(event(), ts(10, 30))
        self.assertEqual(len(self.state.escalated(bucket, 5)), 1)
        self.assertIn("6×", hourly_message(bucket, self.state.escalated(bucket, 5), self.state.zone))
        self.state.finish_hour(key)
        day, daily = self.state.due("daily", ts(3, 1, 6))[0]
        self.assertEqual(sum(g["count"] for g in daily["groups"].values()), 7)
        self.assertIn("7 occurrences", daily_message([daily], self.state.zone, True))
        self.state.finish_day(day)
        self.assertFalse(self.state.days)

    def test_repeat_cooldown_per_signature_and_restart(self):
        for _ in range(11):
            self.state.observe(event("A"), ts(10, 15))
        key, bucket = self.state.due("hourly", ts(11, 1))[0]
        eligible = self.state.hourly_eligible(bucket, 10, ts(11, 1), 6)
        self.assertEqual(len(eligible), 1)
        self.state.mark_hourly_sent(eligible, ts(11, 1))
        self.state.finish_hour(key, "accepted")
        restored = ScheduledState(self.state.snapshot(), "Europe/Brussels")
        for _ in range(11):
            restored.observe(event("A"), ts(11, 15))
            restored.observe(event("B"), ts(11, 15))
        key, bucket = restored.due("hourly", ts(12, 1))[0]
        eligible = restored.hourly_eligible(bucket, 10, ts(12, 1), 6)
        self.assertEqual([g["message"] for g in eligible.values()], ["B"])
        self.assertEqual(len(restored.hourly_eligible(bucket, 10, ts(12, 1), 0)), 2)
        self.assertEqual(len(restored.hourly_eligible(bucket, 10, ts(17, 0), 6)), 1)
        self.assertEqual(len(restored.hourly_eligible(bucket, 10, ts(17, 1), 6)), 2)
        self.assertEqual(sum(g["count"] for b in restored.days.values() for g in b["groups"].values()), 33)

    def test_default_threshold_and_failed_delivery_do_not_start_cooldown(self):
        self.assertEqual(DEFAULT_HOURLY_THRESHOLD, 20)
        for _ in range(20):
            self.state.observe(event(), ts(10, 15))
            self.state.observe(event("other"), ts(10, 15))
        _, bucket = self.state.due("hourly", ts(11, 1))[0]
        self.assertFalse(self.state.hourly_eligible(bucket, DEFAULT_HOURLY_THRESHOLD, ts(11, 1), 6))
        self.state.observe(event(), ts(10, 30))
        self.state.failed("hourly", ts(11, 1))
        eligible = self.state.hourly_eligible(bucket, DEFAULT_HOURLY_THRESHOLD, ts(11, 6), 6)
        self.assertEqual([g["count"] for g in eligible.values()], [21])
        self.assertFalse(self.state.last_hourly_email)

    def test_config_migration(self):
        for version, old, expected in (
            (1, 5, 20), (1, 10, 20), (1, 15, 15),
            (2, 5, 5), (2, 10, 20), (2, 15, 15), (2, 30, 30),
        ):
            with self.subTest(version=version, old=old):
                data = {"hourly_threshold": old, "hourly_enabled": False}
                options = {"hourly_repeat_hours": 0}
                self.assertEqual(migrate_settings(data, options, version=version),
                                 ({**data, "hourly_threshold": expected}, options))
                # A saved option wins over the original setup value.
                original = {"hourly_threshold": 15 if old == 10 else 10}
                override = {**options, "hourly_threshold": old}
                self.assertEqual(migrate_settings(original, override, version=version),
                                 (original, {**options, "hourly_threshold": expected}))
        for version in (1, 2):
            self.assertEqual(migrate_settings({}, {}, version=version), ({"hourly_threshold": 20}, {}))

    def test_filtered_and_restart(self):
        warning = {"level": "WARNING", "name": "homeassistant.loader", "source": "loader.py",
                   "message": "We found a custom integration test which has not been tested by Home Assistant. This component might cause stability problems, be sure to disable it if you experience issues with Home Assistant"}
        for _ in range(20):
            self.state.observe(warning, ts(10, 15))
        restored = ScheduledState(self.state.snapshot(), "Europe/Brussels")
        self.assertFalse(restored.hours)
        key, bucket = restored.due("daily", ts(3, 1, 6))[0]
        self.assertEqual(bucket["ignored"]["untested_custom_integration"], 20)
        self.assertIn("20 occurrences", daily_message([bucket], restored.zone, True))
        self.assertEqual(daily_message([bucket], restored.zone, False), "")
        restored.finish_day(key)
        self.assertEqual(restored.ignored["untested_custom_integration"]["pending"], 0)

    def test_independent_retries_and_cutoff(self):
        self.state.observe(event(), ts(2, 59))
        self.state.observe(event(), ts(3, 0))
        self.state.failed("daily", ts(3, 1))
        self.assertFalse(self.state.due("daily", ts(3, 2)))
        self.assertTrue(self.state.due("hourly", ts(3, 2)))
        key, bucket = self.state.due("daily", ts(3, 6))[0]
        self.state.finish_day(key)
        self.assertEqual(sum(g["count"] for b in self.state.days.values() for g in b["groups"].values()), 1)
        self.assertEqual(next(iter(self.state.groups.values()))["unreported"], 1)

    def test_dst_calendar_day(self):
        start, end = self.state.daily_bounds(datetime(2026, 3, 28, 12, tzinfo=timezone.utc))
        self.assertEqual(end-start, timedelta(hours=23))
        start, end = self.state.daily_bounds(datetime(2026, 10, 24, 12, tzinfo=timezone.utc))
        self.assertEqual(end-start, timedelta(hours=25))

    def test_legacy_not_hourly(self):
        old = ErrorDigestState()
        for _ in range(12):
            old.observe(event(), ts(10, 15))
        upgraded = ScheduledState(old.snapshot(), "Europe/Brussels", now=ts(11))
        self.assertFalse(upgraded.hours)
        bucket = next(iter(upgraded.days.values()))
        self.assertFalse(bucket["groups"])
        self.assertIn("period unknown", daily_message([bucket], upgraded.zone, True))


if __name__ == "__main__":
    unittest.main()
