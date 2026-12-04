"""v2 writes that change configuration must be written to disk."""
import uuid

import pytest

HEADERS = {"hue-application-key": "testkey"}


@pytest.fixture()
def save_config(app_client):
    import configManager
    mock = configManager.bridgeConfig.save_config
    mock.reset_mock()
    return mock


@pytest.fixture()
def light(app_client, bridge_cfg):
    from HueObjects.Light import Light
    new_light = Light({"name": "probe", "modelid": "LCT015", "id_v1": "1",
                       "id_v2": str(uuid.uuid4()), "protocol": "dummy"})
    bridge_cfg["lights"]["1"] = new_light
    return new_light


def _create_room(app_client):
    body = {"type": "room", "metadata": {"name": "probe", "archetype": "kitchen"}, "children": []}
    resp = app_client.post("/clip/v2/resource/room", json=body, headers=HEADERS)
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return resp.get_json()["data"][0]["rid"]


def test_post_saves_config(app_client, save_config):
    _create_room(app_client)
    assert save_config.called


def test_delete_saves_config(app_client, save_config):
    room_id = _create_room(app_client)
    save_config.reset_mock()

    resp = app_client.delete("/clip/v2/resource/room/" + room_id, headers=HEADERS)

    assert resp.status_code == 200
    assert save_config.called


def test_room_rename_saves_config(app_client, save_config):
    room_id = _create_room(app_client)
    save_config.reset_mock()

    app_client.put("/clip/v2/resource/room/" + room_id,
                   json={"metadata": {"name": "renamed"}}, headers=HEADERS)

    assert save_config.called


def test_light_rename_saves_config(app_client, save_config, light):
    app_client.put("/clip/v2/resource/light/" + light.id_v2,
                   json={"metadata": {"name": "renamed"}}, headers=HEADERS)
    assert save_config.called


def test_light_state_change_does_not_write_to_disk(app_client, save_config, light):
    app_client.put("/clip/v2/resource/light/" + light.id_v2,
                   json={"on": {"on": True}, "dimming": {"brightness": 50}}, headers=HEADERS)
    assert not save_config.called


def test_failed_put_does_not_write_to_disk(app_client, save_config):
    resp = app_client.put("/clip/v2/resource/not_a_resource/1", json={}, headers=HEADERS)
    assert resp.status_code == 500
    assert not save_config.called


@pytest.mark.parametrize("resource,body,transient", [
    ("light", {"on": {"on": True}}, True),
    ("light", {"dimming": {"brightness": 10}}, True),
    ("light", {"metadata": {"name": "x"}}, False),
    ("grouped_light", {"on": {"on": False}}, True),
    ("scene", {"recall": {"action": "active"}}, True),
    ("scene", {"metadata": {"name": "x"}}, False),
    ("smart_scene", {"recall": {"action": "activate"}}, True),
    ("entertainment_configuration", {"action": "start"}, True),
    ("entertainment_configuration", {"metadata": {"name": "x"}}, False),
    ("room", {"children": []}, False),
    ("behavior_instance", {"enabled": False}, False),
    ("motion", {"enabled": False}, False),
])
def test_transient_change_classification(app_client, resource, body, transient):
    from flaskUI.v2restapi import isTransientV2Change
    assert isTransientV2Change(resource, body) is transient


def test_grouped_light_change_does_not_write_to_disk(app_client, save_config):
    room_id = _create_room(app_client)
    grouped = app_client.get("/clip/v2/resource/grouped_light", headers=HEADERS).get_json()["data"]
    save_config.reset_mock()

    resp = app_client.put("/clip/v2/resource/grouped_light/" + grouped[0]["id"],
                          json={"on": {"on": True}}, headers=HEADERS)

    assert resp.status_code == 200
    assert not save_config.called


def test_unauthorized_writes_do_not_write_to_disk(app_client, save_config):
    bad = {"hue-application-key": "wrong"}
    assert app_client.post("/clip/v2/resource/room", json={}, headers=bad).status_code == 403
    assert app_client.delete("/clip/v2/resource/room/1", headers=bad).status_code == 403
    assert not save_config.called
