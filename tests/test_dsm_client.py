import pytest

from dsm_client import DSM, DSMError


def ok(data=None):
    return {"success": True, "data": data or {}}


async def test_call_discovers_logs_in_and_passes_sid(fake_dsm, client):
    fake_dsm.handlers[("SYNO.Core.System", "info")] = ok({"model": "DS920+"})
    assert await client.call("SYNO.Core.System", "info") == {"model": "DS920+"}
    api, method, params = fake_dsm.calls[-1]
    assert (api, method) == ("SYNO.Core.System", "info")
    assert params["_sid"] == "sid-1"
    assert params["version"] == "3"  # maxVersion from discovery


async def test_login_sends_credentials_and_caps_version(fake_dsm, client):
    await client.login()
    login = next(p for a, m, p in fake_dsm.calls if m == "login")
    assert login["account"] == "svc" and login["passwd"] == "pw"
    assert login["version"] == "7"
    assert "otp_code" not in login and "device_id" not in login


async def test_login_includes_otp_and_device_id_when_set(fake_dsm):
    c = DSM("http://nas.test:5000", "svc", "pw", otp_code="123456", device_id="dev")
    await c.login()
    login = next(p for a, m, p in fake_dsm.calls if m == "login")
    assert login["otp_code"] == "123456" and login["device_id"] == "dev"


async def test_explicit_version_overrides_discovery(fake_dsm, client):
    fake_dsm.handlers[("SYNO.Core.System", "info")] = ok()
    await client.call("SYNO.Core.System", "info", version=1)
    assert fake_dsm.calls[-1][2]["version"] == "1"


async def test_list_dict_bool_params_are_json_encoded(fake_dsm, client):
    fake_dsm.handlers[("SYNO.Docker.Container", "list")] = ok()
    await client.call("SYNO.Docker.Container", "list",
                      params={"limit": -1, "names": ["a"], "opts": {"x": 1}, "flag": True})
    p = fake_dsm.calls[-1][2]
    assert p["limit"] == "-1"
    assert p["names"] == '["a"]'
    assert p["opts"] == '{"x": 1}'
    assert p["flag"] == "true"


async def test_expired_session_relogs_once_and_retries(fake_dsm, client):
    attempts = []

    def handler(params):
        attempts.append(params["_sid"])
        return {"success": False, "error": {"code": 106}} if len(attempts) == 1 else ok({"n": 1})

    fake_dsm.handlers[("SYNO.Core.System", "info")] = handler
    assert await client.call("SYNO.Core.System", "info") == {"n": 1}
    assert attempts == ["sid-1", "sid-2"]
    assert fake_dsm.logins == 2


async def test_persistent_session_error_raises_after_one_retry(fake_dsm, client):
    fake_dsm.handlers[("SYNO.Core.System", "info")] = {"success": False, "error": {"code": 119}}
    with pytest.raises(DSMError, match="error code 119"):
        await client.call("SYNO.Core.System", "info")
    assert fake_dsm.logins == 2


async def test_api_error_raises(fake_dsm, client):
    fake_dsm.handlers[("SYNO.Core.System", "info")] = {"success": False, "error": {"code": 103}}
    with pytest.raises(DSMError, match=r"SYNO.Core.System.info failed: error code 103"):
        await client.call("SYNO.Core.System", "info")


async def test_unknown_api_raises(fake_dsm, client):
    with pytest.raises(DSMError, match="not available"):
        await client.call("SYNO.Nope", "get")


@pytest.mark.parametrize("code,hint", [(400, "incorrect password"), (403, "2FA"), (999, "error code 999")])
async def test_login_failure_hints(fake_dsm, client, code, hint):
    fake_dsm.login_error = code
    with pytest.raises(DSMError, match=hint):
        await client.login()


async def test_ping(fake_dsm, client):
    assert await client.ping() is True
    fake_dsm.login_error = 400
    assert await DSM("http://nas.test:5000", "svc", "bad").ping() is False


async def test_logout_clears_sid(fake_dsm, client):
    await client.login()
    await client.logout()
    assert client._sid is None
    assert fake_dsm.calls[-1][1] == "logout"
