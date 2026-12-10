# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html):

- **MAJOR**: a tool is removed or renamed, a tool's parameters or result shape
  change incompatibly, or a configuration variable changes meaning.
- **MINOR**: new tools, new optional parameters.
- **PATCH**: bug fixes and documentation.

## [Unreleased]

## [1.1.0] - 2026-12-10

### Added
- Test coverage badge in the README. CI computes coverage (excluding `tests/`)
  on every push to `main` and publishes it as a shields.io endpoint JSON on the
  `badges` branch.

## [1.0.0] - 2026-12-10

First versioned release. Everything before this was unversioned development.

### Added
- Tools for DSM health, API discovery, system info, storage, utilization, and
  Container Manager (list, detail, start/stop/restart, logs, projects).
- Synology Web API client with lazy API discovery, a cached session, and one
  automatic re-login when the session expires.
- `DSM_ENABLE_RAW_CALL` setting: `dsm_raw_call` is only registered when it is
  `true`.
- `dsm_health` and the startup log report the server version.
- Test suite (pytest + respx, no network), GitHub Actions CI and a tag-driven
  release workflow.
- MIT license.

### Changed
- **Breaking:** `dsm_raw_call`, which can invoke any DSM API method, is now off
  by default. Set `DSM_ENABLE_RAW_CALL=true` to keep using it.
- **Breaking:** the server refuses to start when `MCP_AUTH_TOKEN` is empty, and
  rejects every request if started some other way. Set
  `MCP_ALLOW_UNAUTHENTICATED=true` to opt out for local development only.
- Bearer tokens are compared in constant time; 401 responses include
  `WWW-Authenticate: Bearer`.
- Example configuration now defaults to HTTPS for DSM and contains no
  host-specific addresses.

### Fixed
- The compose file's comment said the port was localhost-only while it was
  published on every interface; the comment now matches the behavior.

[Unreleased]: https://github.com/dogeared/dsm-mcp/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/dogeared/dsm-mcp/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/dogeared/dsm-mcp/releases/tag/v1.0.0
