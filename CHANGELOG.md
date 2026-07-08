# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.1] - 2026-07-08

### Added

- GH Actions CI workflow matrix for Python 3.11, 3.12, 3.13, and 3.14
- GH Actions Docker build and push workflow for `ghcr.io/chbrandt/interlink-echo-plugin:latest` and `ghcr.io/chbrandt/interlink-echo-plugin:<tag>` on new tags
- GH Action linting workflow for ruff

## [0.2] - 2026-07-07

### Added

- Simulated SLURM-style pod lifecycle (`waiting` -> `running` -> `terminated`)
  driven by a time-based state machine in `PodStore`, advancing on each
  `/status` call from the persisted `created_at` timestamp
- Pod-to-job mapping with a synthetic `jid` (`echo-<n>`), mirroring Slurm's JID
- SLURM-style job output file (`slurm-<jid>.out`) written on `/create`, containing
  a synthetic SLURM preamble and the full pod manifest as JSON; lifecycle
  transition lines are appended as the pod advances
- Disk persistence of the pod store (`state.json` written atomically) plus
  per-pod directories, so the lifecycle resumes correctly after a restart
- `/getLogs` now serves the job output file and honors `tail`, `limitBytes`,
  `timestamps`, `sinceSeconds`, and `sinceTime` (matching the docker/slurm
  plugin GetLogs handlers)
- `EchoConfig.yaml` configuration file with `config.py` loader, resolving the
  config path as `ECHOCONFIGPATH` env -> `/etc/interlink/EchoConfig.yaml` ->
  built-in defaults, with environment-variable overrides applied last
  (mirrors the Go plugins' `NewSlurmConfig()` precedence)
- `__main__` reads `SidecarPort` from the config instead of hardcoding port 4000
- Test suite covering config loading (defaults, file, env overrides) and the
  pod lifecycle, persistence, log slicing, and delete behavior

### Changed

- The four endpoints (`/create`, `/delete`, `/status`, `/getLogs`) are wired to
  `PodStore` instead of returning static stub responses
- `Dockerfile` bakes in `EchoConfig.yaml`, adds a `/data` volume for persisted
  state, and runs via the `python -m interlink_echo_plugin` entrypoint
- `README` rewritten with Configuration, Simulated Lifecycle, Job Output File,
  and Persistence sections, and updated endpoint descriptions
- `requirements.txt` adds `pyyaml>=6.0`; `pyproject.toml` adds an optional
  `[test]` extra

### Fixed

- `Dockerfile` referenced the non-existent `plugin.py`/`plugin:app` from the old
  single-file layout; now copies the `interlink_echo_plugin` package and runs
  `interlink_echo_plugin:app`
- README install URL pointed at the non-existent `v0.1.1` tag; corrected to
  `v0.1.0`
- README and Dockerfile used stale `interlink-minimalist-plugin` naming and a
  wrong Docker build context; corrected to `interlink-echo-plugin` with
  `-f docker/Dockerfile`

## [0.1.0] - 2026-05-31

### Added

- Initial implementation of the four interLink plugin endpoints: `/create`,
  `/delete`, `/status`, and `/getLogs`
- FastAPI application using the official `interlink-plugin-sdk` Python package
  for type-safe request/response models
- Pretty-prints all incoming requests to stdout (the "echo" behavior)
- `pyproject.toml` packaging with the `interlink-echo-plugin` console entrypoint
- `Dockerfile` for container deployment

[Unreleased]: https://github.com/chbrandt/interlink-echo-plugin/compare/v0.2...HEAD
[0.2]: https://github.com/chbrandt/interlink-echo-plugin/releases/tag/v0.2
[0.1.0]: https://github.com/chbrandt/interlink-echo-plugin/releases/tag/v0.1.0
