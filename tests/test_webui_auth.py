"""Web UI routes must not serve unauthenticated remote clients."""
import pytest

REMOTE = {"REMOTE_ADDR": "192.0.2.10"}

PROTECTED_GET = [
    "/get-key", "/lights", "/sensors", "/light-types", "/save",
    "/download_log", "/download_debug", "/restart", "/info",
]


@pytest.fixture()
def no_restart(monkeypatch):
    import os
    calls = []
    monkeypatch.setattr(os, "execl", lambda *args: calls.append(args))
    return calls


@pytest.mark.parametrize("path", PROTECTED_GET)
def test_remote_get_without_session_is_redirected_to_login(app_client, no_restart, path):
    resp = app_client.get(path, environ_base=REMOTE)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]
    assert no_restart == []


@pytest.mark.parametrize("path", ["/light-types", "/tradfri"])
def test_remote_post_without_session_is_redirected_to_login(app_client, path):
    resp = app_client.post(path, json={}, environ_base=REMOTE)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_get_key_does_not_leak_api_key_to_remote_client(app_client, api_key):
    resp = app_client.get("/get-key", environ_base=REMOTE)
    assert api_key not in resp.get_data(as_text=True)


def test_local_save_and_restart_stay_available_for_updater(app_client, no_restart):
    local = {"REMOTE_ADDR": "127.0.0.1"}
    assert app_client.get("/save", environ_base=local).status_code == 200
    assert app_client.get("/restart", environ_base=local).status_code == 200
    assert len(no_restart) == 1


def test_request_from_bridge_own_address_counts_as_local(app_client, bridge_cfg):
    bridge_cfg["config"]["ipaddress"] = "192.0.2.50"
    own = {"REMOTE_ADDR": "192.0.2.50"}
    assert app_client.get("/save", environ_base=own).status_code == 200


@pytest.fixture()
def logged_in(app_client, bridge_cfg):
    bridge_cfg["config"]["users"]["admin@example.com"] = {"password": "unused"}
    with app_client.session_transaction() as session:
        session["_user_id"] = "admin@example.com"
        session["_fresh"] = True


def test_logged_in_remote_user_gets_key(app_client, logged_in, api_key):
    resp = app_client.get("/get-key", environ_base=REMOTE)
    assert resp.status_code == 200
    assert resp.get_data(as_text=True) == api_key


def test_logged_in_remote_user_can_save_and_restart(app_client, logged_in, no_restart):
    assert app_client.get("/save", environ_base=REMOTE).status_code == 200
    assert app_client.get("/restart", environ_base=REMOTE).status_code == 200
    assert len(no_restart) == 1


def test_session_for_unknown_user_is_rejected(app_client):
    with app_client.session_transaction() as session:
        session["_user_id"] = "ghost@example.com"
    assert app_client.get("/get-key", environ_base=REMOTE).status_code == 302


def test_login_page_stays_public(app_client):
    assert app_client.get("/login", environ_base=REMOTE).status_code == 200
