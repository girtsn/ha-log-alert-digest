"""Real HA fixtures with temporary on-disk integration storage."""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from ha_support import LEGACY_MINIMUM, assert_matched_environment, load_common


@pytest.fixture
def actual_config_dir(tmp_path, monkeypatch):
    if LEGACY_MINIMUM:
        from homeassistant.components import http

        # The test websocket client supplies its own loopback server. Do not
        # also bind Core's production HTTP listener to the host's default port.
        monkeypatch.setattr(http, "start_http_server_and_save_config", AsyncMock())
        # This older matched fixture predates hass_config_dir. Configure its
        # supported constructor boundary before the parent hass fixture runs.
        # Stage the actual integration as a normal temporary HA installation.
        common = load_common()
        monkeypatch.setattr(common, "get_test_config_dir", lambda *parts: str(tmp_path.joinpath(*parts)))
        components = tmp_path / "custom_components"
        components.mkdir()
        (components / "__init__.py").touch()
        source = Path(__file__).resolve().parents[2] / "custom_components/log_error_digest"
        (components / "log_error_digest").symlink_to(source, target_is_directory=True)
    return str(tmp_path)


@pytest.fixture
def hass(actual_config_dir, hass):
    # Resolving actual_config_dir first also isolates the legacy parent fixture.
    assert hass.config.config_dir == actual_config_dir
    return hass


@pytest.fixture(autouse=True)
def matched_core(request):
    assert_matched_environment()
    if LEGACY_MINIMUM:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture
def hass_config_dir(actual_config_dir):
    return actual_config_dir


@pytest.fixture
def hass_storage():
    # Override the fixture's mocked Store IO: these tests exercise real local
    # Store serialization and reload in the temporary configuration directory.
    return {}


def pytest_sessionfinish(session, exitstatus):
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    rejected = any(reporter.stats.get(key) for key in ("skipped", "xfailed", "xpassed"))
    if not session.testscollected or rejected:
        session.exitstatus = 1
