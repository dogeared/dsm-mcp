"""Shared fixtures for dsm-mcp.

Env vars are set before importing project modules (config.py builds the DSM
client at import time). A fake DSM Web API is served through respx so nothing
leaves the process.
"""
from __future__ import annotations

import os

os.environ.update({
    "DSM_URL": "http://nas.test:5000",
    "DSM_ACCOUNT": "svc",
    "DSM_PASSWORD": "pw",
    "MCP_AUTH_TOKEN": "test-token",
})
for _k in ("DSM_ENABLE_RAW_CALL", "MCP_ALLOW_UNAUTHENTICATED", "DSM_OTP_CODE", "DSM_DEVICE_ID"):
    os.environ.pop(_k, None)

import httpx  # noqa: E402
import pytest  # noqa: E402
import respx  # noqa: E402

import config  # noqa: E402
from dsm_client import DSM  # noqa: E402

API_INFO = {
    "SYNO.API.Auth": {"path": "entry.cgi", "minVersion": 1, "maxVersion": 7},
    "SYNO.Core.System": {"path": "entry.cgi", "minVersion": 1, "maxVersion": 3},
    "SYNO.Docker.Container": {"path": "entry.cgi", "minVersion": 1, "maxVersion": 1},
}


class FakeDSM:
    """Minimal stand-in for the DSM Web API.

    `handlers[(api, method)]` returns the JSON envelope for a call. Login always
    succeeds with sid "sid-1" unless `login_error` is set. Every request is
    recorded in `calls` as (api, method, params).
    """

    def __init__(self) -> None:
        self.handlers: dict = {}
        self.calls: list = []
        self.login_error: int | None = None
        self.logins = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        p = dict(request.url.params)
        api, method = p.get("api"), p.get("method")
        self.calls.append((api, method, p))
        if api == "SYNO.API.Info":
            wanted = p.get("query", "all")
            data = API_INFO if wanted == "all" else {
                k: v for k, v in API_INFO.items() if k in wanted.split(",")
            }
            return httpx.Response(200, json={"success": True, "data": data})
        if api == "SYNO.API.Auth" and method == "login":
            self.logins += 1
            if self.login_error:
                return httpx.Response(200, json={"success": False, "error": {"code": self.login_error}})
            return httpx.Response(200, json={"success": True, "data": {"sid": f"sid-{self.logins}"}})
        if api == "SYNO.API.Auth" and method == "logout":
            return httpx.Response(200, json={"success": True})
        handler = self.handlers.get((api, method))
        if handler is None:
            return httpx.Response(200, json={"success": False, "error": {"code": 102}})
        return httpx.Response(200, json=handler(p) if callable(handler) else handler)


@pytest.fixture
def fake_dsm():
    fake = FakeDSM()
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as router:
        router.route(host="nas.test").mock(side_effect=fake)
        yield fake


@pytest.fixture
def client(monkeypatch):
    """A fresh DSM client (no cached sid/discovery) installed as config.DSM_CLIENT."""
    c = DSM("http://nas.test:5000/", "svc", "pw")
    monkeypatch.setattr(config, "DSM_CLIENT", c)
    return c
