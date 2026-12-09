# Changelog

What changed in each release of the MD QC Agent. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
the policy in [docs/RELEASING.md](./docs/RELEASING.md). Install files for each
release are on the [releases page](https://github.com/MassDynamics/md-qc/releases).

## [Unreleased]

### Added
- Test builds: a version such as `1.4.0rc1` is published as a GitHub
  pre-release, which installed agents are not offered.
- `scripts/set_version.py` sets the version in every file that holds it, and a
  test checks they agree.

### Fixed
- An agent on a test build is offered the release that follows it. Versions
  are now compared with the standard `packaging` rules.
- The setup program builds for a test-build version: Windows' file version
  takes the numeric part only.
- A release tag that doesn't match the version in `pyproject.toml` stops the
  release.

## [1.3.0] - 2026-12-07

### Added
- SPD from the run length: the chromatogram length identifies 200, 300 and
  500 SPD, with the file name as the fallback. The table is a setting.
- Watch subfolders, per instrument, up to four levels (off by default).
- Settings: QC thresholds per SPD; a blank cell uses the global value.
- The tray restarts an agent that stopped unexpectedly, has a *Start agent*
  item while it is down, and reports a watch folder that goes and comes back.

### Changed
- Digest efficiency is the cleaved peptide over every miss-cleaved form, and
  is reported for PCD runs only. SSC runs send `digest_efficiency_pct` as null.
- The Gold standards page shows retention time in seconds.

### Fixed
- A watch folder that can't be reached no longer stops the agent.

## [1.2.4] - 2026-11-24

### Fixed
- Extraction works on PCs with a non-English regional format.

## [1.2.3] - 2026-11-23

### Fixed
- The setup wizard saves the cloud option and API token from its last step.

## [1.2.2] - 2026-11-17

### Added
- A setup wizard on a new install.
- A bundled 48-peptide HeLa method that needs no spectral libraries.

### Changed
- Licensed under Apache-2.0. Releases up to and including 1.2.1 remain MIT.
- The crash report link no longer puts file names or tracebacks into a public
  issue.

### Fixed
- A new install works from the first file: the method and report are put in
  the methods folder.
- A failing file is tried three times and then waits, instead of re-running
  on every scan.

## [1.2.1] - 2026-10-29

### Fixed
- A well position no longer implies a QC type.

### Added
- A one-page site preparation guide.

## [1.2.0] - 2026-10-28

### Added
- PCD and SSC naming, and an upload hold until gold standards are saved.
- `MDQC-Setup-<version>.exe`: the agent with its own Python, for USB installs
  without administrator rights.
- A one-step install script with a tray icon.
- Payloads record the installed Skyline version.

### Fixed
- Upgrades replace the runtime cleanly and take over from a script install.

## [1.0.2] - 2026-09-23

### Changed
- Tested on the Python versions instrument PCs have (3.11 to 3.14).

## [1.0.1] - 2026-09-23

### Fixed
- The date order is read from the report, not from the PC's regional settings.

## [1.0.0] - 2026-09-21

First release.

[Unreleased]: https://github.com/MassDynamics/md-qc/compare/v1.3.0...HEAD
[1.3.0]: https://github.com/MassDynamics/md-qc/compare/v1.2.4...v1.3.0
[1.2.4]: https://github.com/MassDynamics/md-qc/compare/v1.2.3...v1.2.4
[1.2.3]: https://github.com/MassDynamics/md-qc/compare/v1.2.2...v1.2.3
[1.2.2]: https://github.com/MassDynamics/md-qc/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/MassDynamics/md-qc/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/MassDynamics/md-qc/compare/v1.0.2...v1.2.0
[1.0.2]: https://github.com/MassDynamics/md-qc/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/MassDynamics/md-qc/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/MassDynamics/md-qc/releases/tag/v1.0.0
