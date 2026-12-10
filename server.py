"""dsm-mcp — a Model Context Protocol server for Synology DSM / Container Manager.

Exposes DSM system, storage and Docker/Container-Manager operations as typed
tools so an MCP client (Claude) can manage the NAS directly over the Synology
Web API — no browser, no DSM login/2FA dance per request. The server logs in
once with a dedicated service account and keeps the session alive itself.

Transport: streamable HTTP. Auth: bearer token (config.MCP_AUTH_TOKEN).

DSM's Web API is version- and model-dependent. Every tool is a thin wrapper
over the generic client, and `dsm_api_discover` + `dsm_raw_call` are included as
escape hatches so you can inspect and call anything your DSM actually exposes if
a specific wrapper's params don't match your DSM version. `dsm_raw_call` can reach
write/destructive methods, so it is opt-in (DSM_ENABLE_RAW_CALL=true).
"""
from __future__ import annotations

import hmac

import json
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

import config
from version import __version__

mcp = FastMCP("dsm-mcp")

_VALID_ACTIONS = {"start", "stop", "restart"}


def _client():
    if config.DSM_CLIENT is None:
        raise ValueError(
            "DSM is not configured. Set DSM_URL, DSM_ACCOUNT and DSM_PASSWORD and restart."
        )
    return config.DSM_CLIENT


def _g(d: dict, *keys, default=None):
    """Fetch the first present key (DSM mixes PascalCase / camelCase)."""
    for k in keys:
        if k in d:
            return d[k]
    return default


def _brief_container(c: dict) -> dict:
    return {
        "name": _g(c, "name", "Name"),
        "image": _g(c, "image", "Image"),
        "status": _g(c, "status", "Status", "state", "State"),
        "cpu": _g(c, "cpu", "Cpu"),
        "memory": _g(c, "mem", "Memory", "memory"),
    }


# ============================================================================
# DISCOVERY / HEALTH
# ============================================================================
@mcp.tool()
async def dsm_health() -> dict:
    """Confirm DSM is reachable and the service account can authenticate.
    Also reports this server's own version under `dsm_mcp_version`."""
    ok = await _client().ping()
    return {"dsm": "up" if ok else "DOWN", "dsm_mcp_version": __version__}


@mcp.tool()
async def dsm_api_discover(query: str = "all") -> Any:
    """List the DSM APIs available on this NAS (path + min/max version). Pass a
    comma-separated list of API names, or 'all'. Use this to find what's callable
    (e.g. the exact SYNO.Docker.* APIs your DSM exposes) before dsm_raw_call."""
    c = _client()
    return await c._raw_get(
        "query.cgi",
        {"api": "SYNO.API.Info", "version": 1, "method": "query", "query": query},
    )


async def dsm_raw_call(
    api: str, method: str, version: Optional[int] = None, params_json: str = "{}"
) -> Any:
    """Escape hatch: call ANY DSM API method directly. `params_json` is a JSON
    object of extra params. Handles auth automatically. Use for endpoints without
    a dedicated tool, or when a wrapper's params don't fit your DSM version.
    CAUTION: can invoke write/destructive methods — you choose the api+method.
    Only available when the server runs with DSM_ENABLE_RAW_CALL=true."""
    try:
        params = json.loads(params_json) if params_json else {}
    except json.JSONDecodeError as e:
        raise ValueError(f"params_json is not valid JSON: {e}")
    return await _client().call(api, method, version=version, params=params)


if config.DSM_ENABLE_RAW_CALL:
    mcp.tool()(dsm_raw_call)


# ============================================================================
# SYSTEM / STORAGE
# ============================================================================
@mcp.tool()
async def dsm_system_info() -> Any:
    """DSM system info: model, DSM version, serial, uptime, temperature, etc."""
    return await _client().call("SYNO.Core.System", "info", params={"type": "all"})


@mcp.tool()
async def dsm_storage() -> Any:
    """Storage overview: volumes, storage pools and disks with capacity/usage
    and health status."""
    return await _client().call("SYNO.Storage.CGI.Storage", "load_info")


@mcp.tool()
async def dsm_utilization() -> Any:
    """Live resource utilization: CPU, memory, network, disk I/O."""
    return await _client().call("SYNO.Core.System.Utilization", "get")


# ============================================================================
# DOCKER / CONTAINER MANAGER
# ============================================================================
@mcp.tool()
async def dsm_docker_containers() -> dict:
    """List Container Manager containers (brief: name, image, status, cpu, mem)."""
    data = await _client().call(
        "SYNO.Docker.Container", "list", params={"limit": -1, "offset": 0}
    )
    containers = data.get("containers", data.get("container", [])) if isinstance(data, dict) else data
    items = [_brief_container(c) for c in (containers or [])]
    return {"count": len(items), "containers": sorted(items, key=lambda x: (x["name"] or ""))}


@mcp.tool()
async def dsm_docker_container(name: str) -> Any:
    """Full detail for one container by name."""
    return await _client().call(
        "SYNO.Docker.Container", "get", params={"name": name}
    )


@mcp.tool()
async def dsm_docker_action(name: str, action: str) -> dict:
    """Start, stop or restart a container by name. WRITE ACTION.
    `action` must be one of: start, stop, restart."""
    action = action.lower().strip()
    if action not in _VALID_ACTIONS:
        raise ValueError(f"action must be one of {sorted(_VALID_ACTIONS)}; got '{action}'.")
    await _client().call("SYNO.Docker.Container", action, params={"name": name})
    return {"container": name, "action": action, "result": "ok"}


@mcp.tool()
async def dsm_docker_logs(name: str, lines: int = 100) -> Any:
    """Recent stdout/stderr for a container (best-effort — the log API varies by
    DSM version; if this errors, use dsm_api_discover to find the log API and
    dsm_raw_call it)."""
    return await _client().call(
        "SYNO.Docker.Container.Log",
        "get",
        params={"name": name, "offset": 0, "limit": lines, "sort_dir": "DESC"},
    )


@mcp.tool()
async def dsm_docker_projects() -> Any:
    """List Container Manager projects (compose stacks). Not present on older
    DSM/Docker versions — use dsm_docker_containers there."""
    return await _client().call("SYNO.Docker.Project", "list")


# --- ASGI app with bearer auth ----------------------------------------------
class _BearerAuth:
    """Minimal pure-ASGI middleware: require `Authorization: Bearer <token>` on
    every HTTP request (pure ASGI so it doesn't interfere with streamable-HTTP /
    SSE responses).

    Fails CLOSED: with no token configured every request gets a 401, unless
    `allow_unauthenticated` is set explicitly (MCP_ALLOW_UNAUTHENTICATED=true).
    The token comparison is constant-time.
    """

    def __init__(self, app, token: str, allow_unauthenticated: bool = False) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode() if token else None
        self.allow_unauthenticated = allow_unauthenticated

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if self.expected is None:
            if self.allow_unauthenticated:
                await self.app(scope, receive, send)
                return
            await self._reject(send)
            return
        headers = dict(scope.get("headers") or [])
        auth = headers.get(b"authorization", b"")
        if not hmac.compare_digest(auth, self.expected):
            await self._reject(send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"text/plain"),
                    (b"www-authenticate", b"Bearer"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": b"Unauthorized"})


app = _BearerAuth(
    mcp.streamable_http_app(), config.MCP_AUTH_TOKEN, config.MCP_ALLOW_UNAUTHENTICATED
)


if __name__ == "__main__":
    import sys

    import uvicorn

    if not config.MCP_AUTH_TOKEN:
        if not config.MCP_ALLOW_UNAUTHENTICATED:
            sys.exit(
                "ERROR: MCP_AUTH_TOKEN is empty. Set a long random token, e.g.\n"
                "  python3 -c \"import secrets; print(secrets.token_urlsafe(48))\"\n"
                "or, ONLY for local development on a trusted machine, set "
                "MCP_ALLOW_UNAUTHENTICATED=true."
            )
        print(
            "WARNING: MCP_ALLOW_UNAUTHENTICATED=true and MCP_AUTH_TOKEN is empty — "
            "the endpoint is UNAUTHENTICATED. Never expose it beyond localhost."
        )
    print(f"dsm-mcp {__version__} listening on {config.HOST}:{config.PORT}")
    uvicorn.run(app, host=config.HOST, port=config.PORT)
