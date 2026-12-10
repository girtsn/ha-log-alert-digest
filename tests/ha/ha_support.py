"""Use exactly matched Core fixtures, including the declared older minimum."""

from importlib import import_module, metadata
import os

CORE_VERSION = metadata.version("homeassistant")
EXPECTED_VERSION = os.environ.get("TEST_HA_VERSION", "2026.11.0")
LEGACY_MINIMUM = CORE_VERSION == "2025.11.3"
FIXTURE_DISTRIBUTION = (
    "pytest-homeassistant-custom-component" if LEGACY_MINIMUM else "pytest-homeassistant"
)
FIXTURE_MODULE = FIXTURE_DISTRIBUTION.replace("-", "_")
def load_common():
    return import_module(FIXTURE_MODULE + ".common")


def assert_matched_environment():
    """Never report a different or silently downgraded Core as qualified."""
    assert CORE_VERSION == EXPECTED_VERSION, (CORE_VERSION, EXPECTED_VERSION)
    expected_fixture = "0.13.297" if LEGACY_MINIMUM else CORE_VERSION
    assert metadata.version(FIXTURE_DISTRIBUTION) == expected_fixture
    other = "pytest-homeassistant" if LEGACY_MINIMUM else "pytest-homeassistant-custom-component"
    try:
        metadata.version(other)
    except metadata.PackageNotFoundError:
        pass
    else:
        raise AssertionError("Install one matched fixture package, never both")
