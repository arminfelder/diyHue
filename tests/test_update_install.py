"""githubInstall must not pass config values through a shell."""
import pytest


@pytest.fixture()
def popen_calls(app_client, bridge_cfg, monkeypatch):
    bridge_cfg["config"]["swupdate2"] = {"state": "noupdates"}
    import services.updateManager as update_manager
    calls = []
    monkeypatch.setattr(update_manager.subprocess, "Popen",
                        lambda *args, **kwargs: calls.append((args, kwargs)))
    return calls


def _request_install(app_client, body):
    body["swupdate2"] = {"state": "allreadytoinstall", "install": True}
    return app_client.put("/api/testkey/config", json=body)


def test_install_runs_script_without_shell(app_client, popen_calls):
    _request_install(app_client, {})
    assert len(popen_calls) == 1
    args, kwargs = popen_calls[0]
    assert args[0] == ["sh", "githubInstall.sh", "http://127.0.0.1:80", "allreadytoinstall"]
    assert not kwargs.get("shell", False)


@pytest.mark.parametrize("address", [
    "127.0.0.1; touch /tmp/pwned #",
    "-o /tmp/x http://example.com",
    "$(id)",
])
def test_config_address_never_reaches_the_command(app_client, popen_calls, address):
    _request_install(app_client, {"ipaddress": address})
    args = popen_calls[0][0][0]
    assert args[2] == "http://127.0.0.1:80"
    assert all(address not in arg for arg in args)


def test_install_marks_update_as_installing(app_client, popen_calls, bridge_cfg):
    _request_install(app_client, {})
    assert bridge_cfg["config"]["swupdate2"]["state"] == "installing"


def test_install_request_without_ready_update_does_nothing(app_client, popen_calls, bridge_cfg):
    app_client.put("/api/testkey/config", json={"swupdate2": {"install": True}})
    assert popen_calls == []
    assert bridge_cfg["config"]["swupdate2"]["state"] == "noupdates"


def test_install_uses_ipv6_bind_address(app_client, popen_calls, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules["configManager"].runtimeConfig.arg, "BIND_IP", "fd00::1")
    _request_install(app_client, {})
    assert popen_calls[0][0][0][2] == "http://[fd00::1]:80"
