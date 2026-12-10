import importlib
import sys

import pytest

import config
import server
from version import __version__


async def _tool_names():
    return {t.name for t in await server.mcp.list_tools()}


async def test_default_tools_exclude_raw_call():
    names = await _tool_names()
    assert "dsm_raw_call" not in names
    assert {"dsm_health", "dsm_api_discover", "dsm_system_info", "dsm_storage",
            "dsm_utilization", "dsm_docker_containers", "dsm_docker_container",
            "dsm_docker_action", "dsm_docker_logs", "dsm_docker_projects"} <= names


async def test_raw_call_registered_when_enabled(monkeypatch):
    monkeypatch.setenv("DSM_ENABLE_RAW_CALL", "true")
    for mod in ("config", "server"):
        sys.modules.pop(mod, None)
    try:
        fresh = importlib.import_module("server")
        assert "dsm_raw_call" in {t.name for t in await fresh.mcp.list_tools()}
    finally:
        monkeypatch.delenv("DSM_ENABLE_RAW_CALL")
        for mod in ("config", "server"):
            sys.modules.pop(mod, None)
        importlib.import_module("server")


async def test_tools_raise_clearly_when_unconfigured(monkeypatch):
    monkeypatch.setattr(config, "DSM_CLIENT", None)
    with pytest.raises(ValueError, match="DSM is not configured"):
        await server.dsm_system_info()


async def test_health_reports_version(fake_dsm, client):
    assert await server.dsm_health() == {"dsm": "up", "dsm_mcp_version": __version__}


async def test_health_down_on_bad_login(fake_dsm, client):
    fake_dsm.login_error = 400
    assert (await server.dsm_health())["dsm"] == "DOWN"


async def test_containers_brief_and_sorted(fake_dsm, client):
    fake_dsm.handlers[("SYNO.Docker.Container", "list")] = {"success": True, "data": {"containers": [
        {"name": "zeta", "image": "z:1", "status": "running"},
        {"Name": "alpha", "Image": "a:1", "State": "exited", "Memory": 5},
    ]}}
    out = await server.dsm_docker_containers()
    assert out["count"] == 2
    assert [c["name"] for c in out["containers"]] == ["alpha", "zeta"]
    assert out["containers"][0] == {"name": "alpha", "image": "a:1", "status": "exited",
                                    "cpu": None, "memory": 5}


async def test_docker_action_validates(fake_dsm, client):
    with pytest.raises(ValueError, match="action must be one of"):
        await server.dsm_docker_action("web", "delete")
    assert fake_dsm.calls == []


async def test_docker_action_calls_api(fake_dsm, client):
    fake_dsm.handlers[("SYNO.Docker.Container", "restart")] = {"success": True, "data": {}}
    out = await server.dsm_docker_action("web", " Restart ")
    assert out == {"container": "web", "action": "restart", "result": "ok"}
    assert fake_dsm.calls[-1][2]["name"] == "web"


async def test_raw_call_rejects_bad_json(client):
    with pytest.raises(ValueError, match="not valid JSON"):
        await server.dsm_raw_call("SYNO.Core.System", "info", params_json="{nope")


async def test_raw_call_passes_params(fake_dsm, client):
    fake_dsm.handlers[("SYNO.Core.System", "info")] = {"success": True, "data": {"ok": 1}}
    assert await server.dsm_raw_call("SYNO.Core.System", "info", params_json='{"type": "all"}') == {"ok": 1}
    assert fake_dsm.calls[-1][2]["type"] == "all"
