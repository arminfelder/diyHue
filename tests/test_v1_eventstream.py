"""v1 writes must reach the v2 event stream."""
import sys
import types
import uuid

import pytest


@pytest.fixture()
def fake_protocol(app_client, monkeypatch):
    """Register a light protocol that records commands and needs no network."""
    module = types.ModuleType("lights.protocols.fakeproto")
    module.commands = []
    module.fail = False

    def set_light(light, data):
        if module.fail:
            raise ConnectionError("device offline")
        module.commands.append(dict(data))

    module.set_light = set_light
    import HueObjects.Light as light_module
    monkeypatch.setattr(light_module, "protocols", light_module.protocols + [module])
    return module


def _add_light(bridge_cfg, protocol):
    from HueObjects.Light import Light
    light = Light({"name": "probe", "modelid": "LCT015", "id_v1": "1",
                   "id_v2": str(uuid.uuid4()), "protocol": protocol})
    bridge_cfg["lights"]["1"] = light
    return light


def _events():
    import HueObjects
    return list(HueObjects.eventstream)


def _reset_events():
    import HueObjects
    HueObjects.eventstream = []


def _light_updates(light):
    return [entry for event in _events() if event["type"] == "update"
            for entry in event["data"] if entry.get("id") == light.id_v2]


def test_v1_put_on_real_protocol_light_emits_update(app_client, bridge_cfg, fake_protocol):
    light = _add_light(bridge_cfg, "fakeproto")
    _reset_events()

    resp = app_client.put("/api/testkey/lights/1/state", json={"on": True})

    assert resp.status_code == 200
    assert fake_protocol.commands == [{"on": True}]
    updates = _light_updates(light)
    assert len(updates) == 1
    assert updates[0]["on"] == {"on": True}


def test_v1_put_emits_update_when_device_is_offline(app_client, bridge_cfg, fake_protocol):
    light = _add_light(bridge_cfg, "fakeproto")
    fake_protocol.fail = True
    _reset_events()

    app_client.put("/api/testkey/lights/1/state", json={"on": True})

    assert light.state["reachable"] is False
    assert len(_light_updates(light)) == 1


def test_v2_put_on_real_protocol_light_emits_one_update(app_client, bridge_cfg, fake_protocol):
    light = _add_light(bridge_cfg, "fakeproto")
    _reset_events()

    app_client.put("/clip/v2/resource/light/" + light.id_v2, json={"on": {"on": True}},
                   headers={"hue-application-key": "testkey"})

    assert len(_light_updates(light)) == 1


def test_carrier_command_for_grouped_protocol_emits_no_light_event(app_client, bridge_cfg, fake_protocol):
    light = _add_light(bridge_cfg, "fakeproto")
    _reset_events()

    light.setV1State({"object": light, "lights": {"topic": {"on": True}}})

    assert _events() == []


@pytest.mark.parametrize("group_type,v2_type", [("Room", "room"), ("Zone", "zone")])
def test_v1_group_create_emits_add_event(app_client, bridge_cfg, group_type, v2_type):
    from HueObjects.Group import Group
    bridge_cfg["groups"]["0"] = Group({"name": "Group 0", "id_v1": "0", "type": "LightGroup"})
    _reset_events()

    resp = app_client.post("/api/testkey/groups", json={"name": "probe", "type": group_type})

    assert resp.status_code == 200
    added = [entry["type"] for event in _events() if event["type"] == "add"
             for entry in event["data"]]
    assert v2_type in added


def test_v1_put_cascades_grouped_light_for_real_protocol_light(app_client, bridge_cfg, fake_protocol):
    from HueObjects.Group import Group
    light = _add_light(bridge_cfg, "fakeproto")
    room = Group({"name": "room", "id_v1": "1", "type": "Room"})
    room.add_light(light)
    bridge_cfg["groups"]["1"] = room
    _reset_events()

    app_client.put("/api/testkey/lights/1/state", json={"on": True})

    grouped = [entry for event in _events() for entry in event["data"]
               if entry.get("type") == "grouped_light" and entry.get("id") == room.id_v2]
    assert len(grouped) == 1
    assert grouped[0]["on"] == {"on": True}


def test_v1_group_action_updates_other_groups_that_own_the_light(app_client, bridge_cfg, fake_protocol):
    from HueObjects.Group import Group
    light = _add_light(bridge_cfg, "fakeproto")
    room = Group({"name": "room", "id_v1": "1", "type": "Room"})
    zone = Group({"name": "zone", "id_v1": "2", "type": "Zone"})
    room.add_light(light)
    zone.add_light(light)
    bridge_cfg["groups"]["1"] = room
    bridge_cfg["groups"]["2"] = zone
    _reset_events()

    resp = app_client.put("/api/testkey/groups/1/action", json={"on": True})

    assert resp.status_code == 200
    assert fake_protocol.commands == [{"on": True}]
    zone_updates = [entry for event in _events() for entry in event["data"]
                    if entry.get("type") == "grouped_light" and entry.get("id") == zone.id_v2]
    assert len(zone_updates) == 1
    assert zone_updates[0]["on"] == {"on": True}


def test_dummy_light_still_emits_exactly_one_update(app_client, bridge_cfg):
    light = _add_light(bridge_cfg, "dummy")
    _reset_events()

    app_client.put("/api/testkey/lights/1/state", json={"on": True})

    assert len(_light_updates(light)) == 1


def test_internal_change_without_advertise_emits_nothing(app_client, bridge_cfg, fake_protocol):
    light = _add_light(bridge_cfg, "fakeproto")
    _reset_events()

    light.setV1State({"on": True}, advertise=False)

    assert fake_protocol.commands == [{"on": True}]
    assert _events() == []
