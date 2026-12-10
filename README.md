# dsm-mcp

[![Version](https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fdogeared%2Fdsm-mcp%2Fmain%2Fpyproject.toml&query=%24.project.version&label=version&color=blue)](CHANGELOG.md)
[![Latest release](https://img.shields.io/github/v/release/dogeared/dsm-mcp?sort=semver&label=release)](https://github.com/dogeared/dsm-mcp/releases)
[![CI](https://github.com/dogeared/dsm-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/dogeared/dsm-mcp/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fdogeared%2Fdsm-mcp%2Fbadges%2Fcoverage.json)](https://github.com/dogeared/dsm-mcp/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/github/license/dogeared/dsm-mcp)](LICENSE)

A [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server for
Synology **DSM** and **Container Manager**. It lets an MCP client such as Claude
check the NAS's health, storage and load, and list, inspect, start, stop and
restart its containers, all over the Synology Web API.

The server logs in once with a dedicated DSM service account and keeps the
session alive itself (re-logging in automatically when DSM expires it), so the
client never deals with DSM logins or 2FA prompts. The account's password never
leaves the server.

```
 MCP client (Claude, Claude Code, …)
        │  HTTPS  +  Authorization: Bearer <MCP_AUTH_TOKEN>
        ▼
 ┌──────────────┐   Synology Web API (session sid)   ┌──────────────┐
 │   dsm-mcp    │ ─────────────────────────────────▶ │  DSM / NAS   │
 │ (Docker, LAN)│                                    │  Container   │
 └──────────────┘                                    │  Manager     │
                                                     └──────────────┘
```

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [1. Create a DSM service account](#1-create-a-dsm-service-account)
- [2. Install and run](#2-install-and-run)
- [Configuration](#configuration)
- [Connecting an MCP client](#connecting-an-mcp-client)
- [Exposing it outside your LAN](#exposing-it-outside-your-lan)
- [Tool reference](#tool-reference)
- [About DSM's API](#about-dsms-api)
- [Example prompts](#example-prompts)
- [Security model](#security-model)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Versioning and releases](#versioning-and-releases)
- [License](#license)

## Features

- **Health and system:** reachability/auth check, model and DSM version, uptime,
  temperature, live CPU/memory/network/disk utilization.
- **Storage:** volumes, storage pools and disks with capacity and health.
- **Containers:** list, full detail, start/stop/restart, recent logs, and
  Container Manager projects (compose stacks).
- **Discovery:** list every API your DSM exposes, with versions.
- **Optional raw access:** `dsm_raw_call` can call any DSM API method. It is
  **off by default** and only registered when `DSM_ENABLE_RAW_CALL=true`.
- **Resilient sessions:** API paths and versions are discovered at call time
  and cached; an expired session triggers one automatic re-login and retry.
- **Small:** `mcp`, `httpx` and `uvicorn`, running as a non-root user.

## Requirements

- A Synology NAS running DSM 7.x with **Container Manager** installed (for the
  container tools; the system and storage tools work without it).
- Docker with Compose v2 (recommended), **or** Python 3.11+.
- Network access from where dsm-mcp runs to DSM's web port (5000 HTTP / 5001
  HTTPS by default).

It's best to run dsm-mcp on a **different machine from the NAS**, so it can
still report on and restart the NAS's containers when the NAS is struggling.
Running it in the NAS's own Container Manager also works.

## 1. Create a DSM service account

Don't point this at your main admin account. In DSM:

1. **Control Panel → User & Group → Create**: a local user such as `mcp-svc`
   with a long random password.
2. **Group membership.** As of DSM 7.2, the Container Manager Web API only
   answers members of the `administrators` group, so the account has to be an
   admin. Use it for nothing else. If you only need the system and storage
   tools, try a non-admin account first.
3. **Application permissions:** deny everything this account doesn't need
   (File Station, SMB/AFP/NFS, etc.).
4. **2FA:** disable it for this account. A headless service can't type a
   rotating code. If your policy enforces 2FA, sign in once interactively with
   "remember this device" and put the resulting device token in `DSM_DEVICE_ID`.
5. **Restrict where it can log in from:** Control Panel → Security → Firewall
   (or Account → allow/block list) so this account is only usable from your LAN.

## 2. Install and run

```bash
git clone https://github.com/dogeared/dsm-mcp.git
cd dsm-mcp
cp config.example.env .env

# Generate a bearer token and paste it into .env as MCP_AUTH_TOKEN
python3 -c "import secrets; print(secrets.token_urlsafe(48))"

# Set DSM_URL, DSM_ACCOUNT and DSM_PASSWORD in .env, then:
docker compose up -d --build
docker logs dsm-mcp          # "dsm-mcp 1.1.0 listening on 0.0.0.0:8788"
```

The DSM login happens on the first tool call, so a clean start doesn't yet
prove the credentials work. Ask your client to run `dsm_health`; it returns
`{"dsm": "up", ...}` when DSM is reachable and the login succeeds.

### Running without Docker

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
set -a; source .env; set +a
python server.py
```

## Configuration

All configuration is through environment variables, normally kept in `.env`
(git-ignored and docker-ignored). `config.example.env` is a commented template.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DSM_URL` | **yes** | – | DSM base URL, e.g. `https://nas.lan:5001`. No `/webapi` suffix. |
| `DSM_ACCOUNT` | **yes** | – | Service account user name. |
| `DSM_PASSWORD` | **yes** | – | Service account password. |
| `DSM_VERIFY_SSL` | no | `true` | Set `false` for DSM's default self-signed certificate. |
| `DSM_OTP_CODE` | no | – | One-time 2FA code. Rarely useful for a daemon since codes rotate. |
| `DSM_DEVICE_ID` | no | – | Trusted-device token for a 2FA-enabled account. |
| `DSM_ENABLE_RAW_CALL` | no | `false` | Register `dsm_raw_call` (can invoke any DSM method, including destructive ones). |
| `MCP_AUTH_TOKEN` | **yes** | – | Bearer token clients must send. The server refuses to start without it. |
| `MCP_ALLOW_UNAUTHENTICATED` | no | `false` | Local development only: allow an empty `MCP_AUTH_TOKEN`. |
| `HOST` | no | `0.0.0.0` | Interface to bind inside the container. |
| `PORT` | no | `8788` | Port to listen on. |

If `DSM_URL`, `DSM_ACCOUNT` or `DSM_PASSWORD` is missing the server still
starts, but every tool returns "DSM is not configured".

**Use HTTPS for `DSM_URL`.** The DSM login API takes the password as a request
parameter, so over plain HTTP it crosses your network unencrypted.

## Connecting an MCP client

The MCP endpoint is `http(s)://<host>:<port>/mcp` and every request must carry
`Authorization: Bearer <MCP_AUTH_TOKEN>`.

**Claude Code**

```bash
claude mcp add --transport http dsm-mcp https://dsm-mcp.example.com/mcp \
  --header "Authorization: Bearer $YOUR_TOKEN"
```

**Claude (web, desktop and mobile)**: Settings → Connectors → *Add custom
connector*, with the `/mcp` URL. The endpoint must be reachable from the
internet over HTTPS, so see [the next section](#exposing-it-outside-your-lan),
and supply the bearer token as the `Authorization` header.

**Other clients**: anything that speaks MCP's streamable HTTP transport and can
send a custom header works the same way.

## Exposing it outside your LAN

Cloud-hosted clients need an HTTPS URL. A Cloudflare Tunnel needs no open
router ports:

1. Create a tunnel in the Cloudflare Zero Trust dashboard and copy its token.
2. Either uncomment the `cloudflared` service in `docker-compose.yml` (token in
   `.env` as `CLOUDFLARE_TUNNEL_TOKEN`) or add a hostname to a tunnel you
   already run.
3. Map the hostname to `http://dsm-mcp:8788` (same compose network) or
   `http://localhost:8788` (tunnel on the host).
4. Strongly consider **Cloudflare Access** in front of it. This endpoint can
   restart containers on your NAS.

The compose file publishes 8788 on all host interfaces. Change it to
`"127.0.0.1:8788:8788"` if a tunnel on the same host is the only way in.

## Tool reference

**Kind** is **read** (never changes anything) or **write** (changes state
immediately). `?` marks an optional parameter.

| Tool | Parameters | Kind | What it does |
|---|---|---|---|
| `dsm_health` | none | read | Confirm DSM is reachable and the service account can authenticate. Also reports this server's own version under `dsm_mcp_version`. |
| `dsm_api_discover` | `query`? | read | List the DSM APIs available on this NAS (path + min/max version). Pass a comma-separated list of API names, or 'all'. Use this to find what's callable (e.g. the exact SYNO.Docker.* APIs your DSM exposes) before dsm_raw_call. |
| `dsm_raw_call` ¹ | `api`, `method`, `version`?, `params_json`? | write | Escape hatch: call ANY DSM API method directly. `params_json` is a JSON object of extra params. Handles auth automatically. Use for endpoints without a dedicated tool, or when a wrapper's params don't fit your DSM version. CAUTION: can invoke write/destructive methods — you choose the api+method. Only available when the server runs with DSM_ENABLE_RAW_CALL=true. |
| `dsm_system_info` | none | read | DSM system info: model, DSM version, serial, uptime, temperature, etc. |
| `dsm_storage` | none | read | Storage overview: volumes, storage pools and disks with capacity/usage and health status. |
| `dsm_utilization` | none | read | Live resource utilization: CPU, memory, network, disk I/O. |
| `dsm_docker_containers` | none | read | List Container Manager containers (brief: name, image, status, cpu, mem). |
| `dsm_docker_container` | `name` | read | Full detail for one container by name. |
| `dsm_docker_action` | `name`, `action` | write | Start, stop or restart a container by name.  `action` must be one of: start, stop, restart. |
| `dsm_docker_logs` | `name`, `lines`? | read | Recent stdout/stderr for a container (best-effort — the log API varies by DSM version; if this errors, use dsm_api_discover to find the log API and dsm_raw_call it). |
| `dsm_docker_projects` | none | read | List Container Manager projects (compose stacks). Not present on older DSM/Docker versions — use dsm_docker_containers there. |

¹ Only registered when `DSM_ENABLE_RAW_CALL=true`.

### `dsm_raw_call` examples

`params_json` is a JSON object of extra parameters. Lists, objects and booleans
are JSON-encoded the way DSM expects.

```text
dsm_api_discover(query="SYNO.Docker")          # what does my DSM expose?
dsm_raw_call(api="SYNO.Docker.Image", method="list",
             params_json='{"limit": -1, "offset": 0}')
```

## About DSM's API

Synology's Web API is **discovery-driven and varies by DSM version and model**.
Every tool resolves the right CGI path and API version at call time through
`SYNO.API.Info`, so the system, storage and utilization tools are robust.

The Container Manager APIs are less consistently documented across releases. If
`dsm_docker_logs`, `dsm_docker_projects` or an action's parameters don't match
your DSM, run `dsm_api_discover` (e.g. `query="SYNO.Docker.Container.Log"` or
`"all"`) to see what your NAS exposes. With `DSM_ENABLE_RAW_CALL=true` you can
then call it directly through `dsm_raw_call`.

Common DSM error codes you may see in tool errors:

| Code | Meaning |
|---|---|
| 102 | API doesn't exist on this DSM |
| 103 | Method doesn't exist |
| 104 | Version not supported |
| 105 | Permission denied (account lacks rights) |
| 106 / 107 / 119 | Session timeout / duplicate login / invalid session (handled by an automatic re-login) |
| 400 | Login: no such account or wrong password |
| 401 | Login: account disabled |
| 403 / 404 / 406 | Login: 2FA required / wrong code / 2FA enforced |

## Example prompts

- "How's the NAS doing? Temperature, load and storage health."
- "Which containers are stopped?"
- "Show me the last 200 log lines from the `jellyfin` container."
- "Restart the `sonarr` container."
- "How full is volume 1, and are any disks reporting problems?"

## Security model

- **Authentication.** A single bearer token protects the endpoint, compared in
  constant time. Use a long random value and rotate it if it leaks. Anyone with
  the token gets every registered tool.
- **Fail closed.** With `MCP_AUTH_TOKEN` empty the server exits at startup and
  the middleware rejects every request even if launched another way.
- **Least privilege.** The DSM account will usually need admin rights for
  Container Manager. Keep it dedicated, LAN-only and stripped of app
  permissions it doesn't need.
- **Write surface.** Without `dsm_raw_call` the only write is container
  start/stop/restart. There are no tools to delete containers, change DSM
  settings, or touch volumes, pools or accounts. Enabling `dsm_raw_call` removes
  that boundary, so leave it off unless you need it.
- **Secrets stay server-side.** The DSM password and session id live only in
  the server's memory and `.env`; tool results never contain them.
- **Transport.** The server speaks plain HTTP. Put TLS in front of it for
  anything beyond your LAN, and use HTTPS for `DSM_URL`.

Found a vulnerability? Please open a
[GitHub security advisory](https://github.com/dogeared/dsm-mcp/security/advisories/new)
rather than a public issue.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Container exits with `MCP_AUTH_TOKEN is empty` | Set the token in `.env`. |
| Client gets `401 Unauthorized` | Token mismatch, or the header isn't `Authorization: Bearer <token>`. |
| `dsm_health` returns `DOWN` | DSM unreachable from the container, wrong URL/port, or a login failure. Check `docker logs dsm-mcp`. |
| `DSM login failed: 2FA (OTP) code required` | Disable 2FA on the service account or set `DSM_DEVICE_ID`. |
| `SSL: CERTIFICATE_VERIFY_FAILED` | DSM's self-signed cert: set `DSM_VERIFY_SSL=false`, or install a trusted cert on DSM. |
| Container tools fail with code 105 | The account lacks Container Manager rights (usually needs `administrators`). |
| Container tools fail with code 102/103 | Your DSM names that API differently. Use `dsm_api_discover`. |
| `dsm_raw_call` isn't listed | It's off by default; set `DSM_ENABLE_RAW_CALL=true` and restart. |

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest                       # whole suite, no NAS needed
pytest --cov                 # with coverage (tests/ excluded)
```

The tests run against a fake DSM Web API served through
[respx](https://lundberg.github.io/respx/) (discovery, login, session expiry and
error codes included), so no real NAS is touched. CI runs them on Python 3.11,
3.12 and 3.13, checks the changelog has an entry for the current version, and
builds the Docker image.

### Project layout

```
server.py      MCP tools + bearer-auth ASGI wrapper
dsm_client.py  Synology Web API client: discovery, login, session refresh
config.py      builds the client and flags from env vars
version.py     reads the version from pyproject.toml
tests/         pytest suite (respx-mocked DSM)
```

## Versioning and releases

The project follows [Semantic Versioning](https://semver.org). The version lives
in one place, `[project].version` in `pyproject.toml`; the server reports it in
its startup log and in `dsm_health` (`dsm_mcp_version`). See
[CHANGELOG.md](CHANGELOG.md) for what counts as major, minor and patch.

To cut a release:

1. Bump `version` in `pyproject.toml` and move the `[Unreleased]` notes in
   `CHANGELOG.md` under a new `## [x.y.z] - YYYY-MM-DD` heading. Merge that.
2. Tag the merge commit and push the tag:
   ```bash
   git tag -a vX.Y.Z -m "vX.Y.Z" && git push origin vX.Y.Z
   ```
3. The **Release** workflow checks the tag matches `pyproject.toml`, runs the
   tests and publishes a GitHub Release using that version's changelog section.

## License

[MIT](LICENSE)
