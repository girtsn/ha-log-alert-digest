"""Daily presentation retains counts without changing evidence or escalation."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import sys
import types
import unittest

package = types.ModuleType("_daily_tests")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "log_error_digest")]
sys.modules[package.__name__] = package
from _daily_tests.schedule import ScheduledState, daily_message, hourly_message

TUYA = "custom_components.tuya_local.device"
FGLAIR = "custom_components.fglair_heatpump_controller"
NOW = datetime(2026, 1, 1, 12, 30, tzinfo=timezone.utc)


def refresh(device, code):
    reason = "Unable to Connect" if code == 901 else "Device Unreachable"
    return (f"Failed to refresh device state for {device}. Device reported error "
            f"{code}: Network Error: {reason}")


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.state = ScheduledState(None, "UTC", now=NOW)

    def log(self, logger, message, count=1, level="WARNING", source="test.py 1", exception=""):
        for _ in range(count):
            self.state.observe({"level": level, "name": logger, "source": source,
                                "message": message, "exception": exception}, NOW)

    def render(self):
        return daily_message(self.state.days.values(), self.state.zone, True)

    def test_tuya_mixed_versions_preserve_all_counts_and_hourly_keys(self):
        for name in ("Fan", "Lamp"):
            self.log(TUYA, refresh(name, 901), 15, "ERROR", "device.py 10")
            self.log(TUYA, refresh(name, 901), 12, source="device.py 20")
            self.log(TUYA, refresh(name, 905), 2)
        self.log(TUYA, refresh("Plug", 905), 21)
        self.state = ScheduledState(self.state.snapshot(), "UTC", now=NOW)
        before = deepcopy(self.state.snapshot())
        result = self.render()
        self.assertIn("79 occurrences · 30 errors · 49 warnings", result)
        self.assertEqual(result.count("Tuya Local"), 1)
        self.assertIn("79× ERROR/WARNING", result)
        self.assertIn("3 named devices, 54× 901, 25× 905", result)
        self.assertNotIn("device.py", result)
        self.assertEqual(self.state.snapshot(), before)
        hour = next(iter(self.state.hours.values()))
        qualifying = self.state.escalated(hour, 20)
        self.assertEqual(len(qualifying), 1)
        self.assertIn(refresh("Plug", 905), hourly_message(hour, qualifying, self.state.zone))
        day = next(iter(self.state.days))
        self.state.finish_day(day)
        self.assertEqual(len(self.state.completed_days[day]["groups"]), 7)

    def test_unrelated_failures_keep_their_own_rows(self):
        self.log(TUYA, refresh("Fan", 901), 99)
        self.log(TUYA, refresh("Fan", 901).replace("901", "904"), level="ERROR")
        self.log(TUYA, refresh("Fan", 901).replace("refresh device state", "send command"))
        self.log("unrelated", refresh("Light", 901))
        self.log(TUYA, refresh("Fan", 901), exception="PermissionError")
        self.log(FGLAIR, "Authentication failed", level="ERROR")
        self.log("example", "Fault " * 50, exception="ValueError: unexpected data")
        result = self.render()
        self.assertEqual(result.count("\n- "), 7)
        self.assertIn("Fan, 99× 901", result)
        self.assertIn("904", result)
        self.assertIn("send command", result)
        self.assertIn("Light", result)
        self.assertIn("PermissionError", result)
        self.assertIn("ValueError: unexpected data", result)
        self.assertLess(result.index("Authentication failed"), result.index("99×"))

    def test_cloud_and_connection_counts_are_messages_not_incidents(self):
        for unit in ("DEMO1", "DEMO2"):
            self.log(FGLAIR, f"Failed to update unit {unit}: FGLairBaseException, Timeout fetching "
                     f"https://ads-field-eu.aylanetworks.com/apiv1/dsns/{unit}/properties.json", 3)
        self.log(FGLAIR, "Failed to request a refresh for unit DEMO1: FGLairGeneralException: "
                 "FGLairBaseException, Timeout fetching https://ads-field-eu.aylanetworks.com/"
                 "apiv1/properties/123/datapoints.json")
        self.log("custom_components.pysmaplus", "", 4, exception="TimeoutError")
        self.log("custom_components.pysmaplus", "Update Failed <class 'TimeoutError'> "
                 "localhost/speedwireem/123", 4)
        self.log("custom_components.pysmaplus", "Error fetching pysmaplus data:", 2, "ERROR")
        self.log("homeassistant.components.unifiprotect.data", "test: Connection lost", 3, "ERROR")
        self.log("homeassistant.components.unifiprotect.data", "test: Connection restored", 2)
        for token in ("one", "two"):
            self.log("uiprotect.websocket", "Websocket disconnect error: "
                     f"wss://example.test/stream?key={token}: Cannot write to closing transport", 1, "ERROR")
        self.log("uiprotect.api", "Console rejected the external arm profile websocket (close code 4500)")
        result = self.render()
        self.assertEqual(result.count("\n- "), 4)
        self.assertIn("FGLair timeouts (6× updates, 1× refresh requests)", result)
        self.assertIn("SMA (8× timeout warnings, 2× fetch errors)", result)
        self.assertIn("UniFi Protect (3× lost, 2× restored, 2× socket errors)", result)
        self.assertIn("4500", result)
        for marker in ("DEMO", "123", "https:", "wss:", "example.test"):
            self.assertNotIn(marker, result)

    def test_deprecations_by_integration_and_unknown_url_redaction(self):
        for field in ("entry_type", "manufacturer"):
            self.log("homeassistant.helpers.frame", "Detected that custom integration 'alpha' "
                     f"accesses ChildDeviceEntry.{field}, which does not exist on child devices at test.py", 2)
        self.log("homeassistant.helpers.frame", "Detected that custom integration 'beta' sets "
                 "DeviceInfo['model']; set the attribute instead, which is deprecated")
        self.log("example", "Failed wss://example.test/?id=123 and https://example.test/ tokenless")
        self.log("homeassistant.helpers.frame", "Unrelated warning")
        result = self.render()
        self.assertIn("Alpha deprecations (2× entry_type, 2× manufacturer)", result)
        self.assertIn("Beta deprecations", result)
        self.assertIn("Unrelated warning", result)
        self.assertNotIn("example.test", result)
        self.state.finish_day(next(iter(self.state.days)))
        self.assertNotIn("example.test", str(self.state.completed_days))

    def test_missed_days_and_carryover_remain_separate(self):
        self.log(TUYA, refresh("Fan", 901), 5)
        first = next(iter(self.state.days.values()))
        second = deepcopy(first)
        second["legacy"] = {"groups": deepcopy(first["groups"]), "ignored": {"withings_webhook_port": 2}}
        result = daily_message([first, second], self.state.zone, True)
        self.assertEqual(result.count("5× WARNING"), 3)
        self.assertEqual(result.count("5 occurrences"), 2)
        self.assertEqual(result.count("2× Withings"), 1)
        self.assertIn("period unknown", result)
        self.assertNotIn("Withings", daily_message([first, second], self.state.zone, False))
