import config


def test_build_returns_none_without_credentials(monkeypatch):
    monkeypatch.setenv("DSM_PASSWORD", "")
    assert config._build() is None


def test_build_reads_env(monkeypatch):
    monkeypatch.setenv("DSM_VERIFY_SSL", "false")
    monkeypatch.setenv("DSM_DEVICE_ID", "dev")
    c = config._build()
    assert c.base == "http://nas.test:5000"
    assert c.verify_ssl is False
    assert c.device_id == "dev"


def test_safe_defaults():
    assert config.DSM_ENABLE_RAW_CALL is False
    assert config.MCP_ALLOW_UNAUTHENTICATED is False
    assert config.PORT == 8788
