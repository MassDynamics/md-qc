# Releasing the MD QC Agent

## Version numbers

Versions follow [Semantic Versioning](https://semver.org/), written as
[PEP 440](https://peps.python.org/pep-0440/):

| Change | Bump | Example |
|---|---|---|
| Fixes only | patch | 1.4.0 → 1.4.1 |
| New features, settings or payload fields that older readers can ignore | minor | 1.4.1 → 1.5.0 |
| A change that breaks the payload, the config file or an upgrade | major | 1.5.0 → 2.0.0 |
| A test build of a coming release | pre-release | 1.5.0rc1, 1.5.0rc2 |

The payload has its own schema version (`schema_version` in every payload, see
[payload-reference](./payload-reference)). Any change to the payload is agreed
with the Mass Dynamics platform team before it is released.

The git tag is `v` plus the version, exactly: `v1.4.0`, `v1.4.0rc1`.

## Making a release

1. Set the version: `python scripts/set_version.py 1.4.0`. It updates
   `pyproject.toml` and `scripts/install.ps1` always, and the README and
   install guides for a release only.
2. Move the `[Unreleased]` entries in [CHANGELOG.md](../CHANGELOG.md) under the
   new version, with today's date.
3. Open a pull request. CI runs the tests, builds the setup program, installs
   and uninstalls it on a clean Windows runner, and checks the version strings
   agree (`tests/unit/test_version_consistency.py`).
4. Merge, then tag the merge commit and push the tag:
   `git tag v1.4.0 && git push origin v1.4.0`.
5. CI publishes the GitHub release with `MDQC-Setup-1.4.0.exe`. It stops if
   the tag doesn't match `pyproject.toml`.

## Test builds

Use a test build when a partner should try a release before installed agents
are offered it.

- Set a pre-release version: `python scripts/set_version.py 1.4.0rc1`. The
  README and install guides keep pointing at the last release.
- Tag `v1.4.0rc1`. CI publishes it as a GitHub **pre-release**, never marked
  latest. Installed agents ask GitHub for the latest release only, so they are
  not offered it.
- Testers install `MDQC-Setup-1.4.0rc1.exe` from the pre-release page, or run
  `install.ps1` from the `v1.4.0rc1` tag.
- When the release ships, a PC on the test build is offered it like any other
  update: 1.4.0rc1 sorts before 1.4.0.
