# Development, compatibility and releases

Read AGENTS.md, current README/release notes, relevant source/tests and active work before changes. This repository owns `log_error_digest` implementation requirements. The owner's private Home Assistant hub coordinates shared interfaces and worker claims; public contributors do not need private household data. Home AI is outside that ecosystem project.

## Requirements and contracts

Preserve existing behavior, public APIs, HA registry identity, Recorder IDs/units/history and persistent stores. Distinguish physical measurements, configuration, derived diagnostics and estimates. Review consumers before changing source semantics. Keep administrator-only APIs, bounded cloud/Recorder load, graceful unavailable/restart behavior, versioned frontend assets and mobile navigation. Household mappings and runtime evidence belong in private configuration; public tests are synthetic.

## Worker protocol

Record task acceptance, exact base, unique branch, path/contract resources and next action on the task issue; central task tracking is the fallback when repository Issues are disabled. Owner ecosystem workers reserve overlapping paths and `@release` using current hub claims ledger SHA compare-and-swap. No automatic claim expiry. Use scoped PRs, inspect concurrent work, reconcile moved bases, require exact checks and expected-head merge, then verify main. Hand over actual evidence and blockers.

## Automated publication

Successful `Validate` validation on a current `main` push triggers the serialized publisher. PR/manual/fork validation cannot publish.

Policy: `.github/release-policy.json`; guard: `.github/release_guard.py`; tests: `python -m unittest discover -s .github -p test_release_guard.py -v`. Canonical guard/test copies are versioned in the private coordination hub and read-only drift audit checks hashes; update intentional guard changes together. There is no runtime dependency on the hub or a private reusable action.

The guard verifies origin/event, successful current default-branch source, manifest/tag agreement, stable numeric ordering and immutable release inventory. Existing stable versions are skipped only when both `custom_components/log_error_digest` and `hacs.json` match the existing tag exactly. A runtime/distribution change without a new version fails. A tag without a stable release is investigated, never retargeted. New versions require `RELEASE_NOTES_{version}.md` (replace the version placeholder where present). Preserve existing source/ZIP HACS layout. Publishers are serialized and never cancel an in-flight publication. Do not merge unrelated default-branch changes while qualification runs.

Documentation/tests/workflow-only improvements with identical installable content require no artificial integration upgrade. Any changed runtime or distribution metadata requires a new integration version and successful publication. Record exact candidate/main SHA, successful validation and publisher runs, actual release/tag and limitations; verify publication by readback. CI/release is not installation or live acceptance. Back up before a later owner-performed HACS upgrade, preserve config entries and history, restart when required, and record installed files/loaded version/functional checks independently. No automatic Recorder repair or physical-setting changes are authorized by governance work.

## Audit follow-up

### Actual Core lifecycle qualification

Keep the existing offline unittest suite separate from `tests/ha` (which is
deliberately not a Python package). The existing `Validate` workflow requires
the actual-Core lifecycle matrix as well as Python/HACS/hassfest checks before
the publisher can qualify a successful default-branch run:

| Core | Python | Fixture distribution |
|---|---|---|
| 2025.11.3 (declared HACS minimum) | 3.13.5 | pytest-homeassistant-custom-component 0.13.297 |
| 2026.11.0 | 3.14.2 | pytest-homeassistant 2026.11.0 |
| 2026.12.1 | 3.14.2 | pytest-homeassistant 2026.12.1 |

The [official fixture package](https://contributors.home-assistant.io/marketplace/guides/testing/)
matches its Core release exactly. The older minimum predates that package; its
legacy fixture is also exactly matched. Never install both fixture packages in
one environment, override the Core pin, suppress lifecycle cleanup failures or
replace real entry/event/Store/timer/permission APIs with source stubs. The
environment assertions reject a wrong Core/fixture pair and qualification rejects
empty, skipped or xfail results. Core/dependency warnings remain visible.

CI installs the exact managed Python interpreter with uv, including build
headers, without depending on an OS-specific GitHub runner Python cache.

For recent Core locally:

```sh
uv venv --managed-python --python 3.14.2 .venv
uv pip install --python .venv/bin/python pytest-homeassistant==2026.11.0
TEST_HA_VERSION=2026.11.0 .venv/bin/python tests/ha/install_dependencies.py
TEST_HA_VERSION=2026.11.0 .venv/bin/python -m pytest
```

Use a separate environment for each baseline. For the minimum, install its exact
fixture with `--constraint tests/ha/minimum-constraints.txt`; the constraint keeps
the old aiodns within its compatible pycares range and changes no runtime
requirements. Install the UI requirements from the pinned Core manifests with
`install_dependencies.py`; do not install an arbitrary latest frontend.

The older fixture is directed to a temporary config directory and staged actual
integration before construction. Its production HTTP listener is not bound to
the host's default port; websocket tests use their own loopback test server.
These are test bootstrap boundaries. Entry setup/unload, event delivery,
timer handling, integration Store IO and permission checks execute actual Core
and production integration code. The tests assert private files, save/unload/load
roundtrips, exactly one listener after reload, strict hourly thresholds,
independent daily totals, failed-delivery retry and persisted cooldown, plus
read-only administrator export and rejection of a read-only user.

This verifies an integration reload and HA service calls, not a cold HA process
restart, external email delivery, hardware or Recorder migration. The internal
System Log handler remains a version-sensitive dependency; future supported-Core
changes must update/qualify the matrix, not silently skip an incompatible case.

2026-12-08 governance: coordination/release safeguards only, unless a separately noted metadata candidate is present. Existing source fixtures/lifecycle coverage and repository licence/topics/Issues status must be assessed honestly; do not mask new validation failures or invent upstream licences. Current exact validation workflows remain authoritative. Four forks have Issues disabled; use central issue #3 for administration follow-up. Missing live evidence remains explicitly unknown.
