"""Install the exact local UI dependencies declared by the pinned Core release."""

import json
from pathlib import Path
import subprocess
import sys

import homeassistant

from ha_support import assert_matched_environment

assert_matched_environment()
components = Path(next(iter(homeassistant.__path__))) / "components"
requirements = set()
for name in ("frontend", "http", "websocket_api", "panel_custom", "persistent_notification", "system_log"):
    manifest = json.loads((components / name / "manifest.json").read_text())
    requirements.update(manifest.get("requirements", []))
if requirements:
    subprocess.run(["uv", "pip", "install", "--python", sys.executable, *sorted(requirements)], check=True)
