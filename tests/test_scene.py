"""
Characterization tests for HueObjects/Scene.py.

Locks the scene recall path (the most-used real flow), v1/v2 serialization,
storelightstate, and save round-trip. Uses lightweight real (weakref-able)
fake lights so WeakKeyDictionary / weakref.ref keying behaves as in production.

Relies on the autouse patch_globals fixture (conftest) to stub
logManager/configManager and evict emulator modules before import.
"""
import sys
import uuid
import weakref

sys.path.insert(0, "BridgeEmulator")


class FakeOwner:
    def __init__(self, username="testkey"):
        self.username = username


class FakeLight:
    """Minimal light exposing only what Scene touches."""
    def __init__(self, id_v1="1"):
        self.id_v1 = id_v1
        self.id_v2 = str(uuid.uuid4())
        self.name = "L" + id_v1
        self.state = {"on": True, "bri": 200, "colormode": "xy", "xy": [0.4, 0.4]}
        self.dynamics = {"status": "none", "speed": 0.5}
        self.protocol = "dummy"
        self.protocol_cfg = {}
        self.setv1_calls = []
        self.update_calls = []

    def setV1State(self, state):
        self.setv1_calls.append(state)

    def updateLightState(self, state):
        self.update_calls.append(state)


def _make_scene(**over):
    from HueObjects.Scene import Scene
    data = {"name": "s", "id_v1": "1", "owner": FakeOwner(), "type": "LightScene"}
    data.update(over)
    return Scene(data)


def _seed(scene, light, state):
    scene.lightstates[light] = state
    scene.lights = [weakref.ref(light)]


# --- activate -------------------------------------------------------------

def test_activate_without_recall_key_defaults_static():
    """project.md guard: callers may pass {seconds,minutes} with no 'recall'."""
    light = FakeLight()
    scene = _make_scene()
    _seed(scene, light, {"on": True, "bri": 200})

    scene.activate({"seconds": 1, "minutes": 0})  # must not KeyError

    assert scene.status == "static"
    assert light.setv1_calls, "light state should have been pushed"
    assert light.update_calls


def test_activate_applies_transitiontime_from_seconds():
    light = FakeLight()
    scene = _make_scene()
    state = {"on": True, "bri": 200}
    _seed(scene, light, state)

    scene.activate({"seconds": 2, "minutes": 0})

    assert light.setv1_calls[-1]["transitiontime"] == 20  # seconds * 10


def test_activate_transition_does_not_stick_to_the_stored_lightstate():
    light = FakeLight()
    scene = _make_scene()
    state = {"on": True, "bri": 200}
    _seed(scene, light, state)

    scene.activate({"recall": {"action": "active", "duration": 60000}})
    scene.activate({})

    assert "transitiontime" not in state
    assert "transitiontime" not in light.setv1_calls[-1]


def test_activate_recall_deactivate_sets_inactive():
    scene = _make_scene()
    scene.status = "static"
    scene.activate({"recall": {"action": "deactivate"}})
    assert scene.status == "inactive"


def test_activate_recall_action_sets_status():
    light = FakeLight()
    scene = _make_scene()
    _seed(scene, light, {"on": True})
    scene.activate({"recall": {"action": "active"}})
    assert scene.status == "active"


# --- getV2Api -------------------------------------------------------------

def test_getv2api_translates_state_to_v2_actions():
    light = FakeLight()
    scene = _make_scene()
    _seed(scene, light, {"on": True, "bri": 200, "xy": [0.4, 0.5], "ct": 300})

    api = scene.getV2Api()

    assert api["type"] == "scene"
    assert api["status"] == {"active": scene.status}
    action = api["actions"][0]["action"]
    assert action["on"] == {"on": True}
    assert action["dimming"]["brightness"] == round(200 / 2.54, 2)  # 78.74
    assert action["color"]["xy"] == {"x": 0.4, "y": 0.5}
    assert action["color_temperature"]["mirek"] == 300
    assert api["actions"][0]["target"] == {"rid": light.id_v2, "rtype": "light"}


def test_getv2api_null_brightness_becomes_one():
    light = FakeLight()
    scene = _make_scene()
    _seed(scene, light, {"on": True, "bri": None})
    action = scene.getV2Api()["actions"][0]["action"]
    assert action["dimming"]["brightness"] == round(1 / 2.54, 2)


# --- getV1Api -------------------------------------------------------------

def test_getv1api_lists_lights_and_states():
    light = FakeLight("3")
    scene = _make_scene()
    _seed(scene, light, {"on": True, "bri": 150})

    api = scene.getV1Api()

    assert api["type"] == "LightScene"
    assert "3" in api["lights"]
    assert api["lightstates"]["3"] == {"on": True, "bri": 150}
    assert api["owner"] == "testkey"
    assert api["locked"] is True


# --- storelightstate ------------------------------------------------------

class FakeGroup:
    def __init__(self, light):
        self.id_v1 = "1"
        self.id_v2 = str(uuid.uuid4())
        self.type = "Room"
        self.name = "room"
        self.lights = [weakref.ref(light)]
        self.state = {"any_on": False}


def test_storelightstate_groupscene_captures_light_state():
    # GroupScene is the production path: group().lights are weakrefs, so the
    # `light()` calls in storelightstate resolve correctly. Scene.__init__
    # already runs storelightstate() when constructed with a group.
    light = FakeLight("7")
    light.state = {"on": True, "bri": 99, "colormode": "ct", "ct": 250}
    group = FakeGroup(light)

    scene = _make_scene(type="GroupScene", group=weakref.ref(group))

    stored = scene.lightstates[light]
    assert stored["on"] is True
    assert stored["bri"] == 99
    assert stored["ct"] == 250
    assert "xy" not in stored  # colormode ct -> no xy captured


# --- save -----------------------------------------------------------------

def test_save_roundtrip_shape():
    light = FakeLight("5")
    scene = _make_scene()
    _seed(scene, light, {"on": True, "bri": 120})

    saved = scene.save()

    assert saved["type"] == "LightScene"
    assert saved["owner"] == "testkey"
    assert "5" in saved["lights"]
    assert saved["lightstates"]["5"] == {"on": True, "bri": 120}
    assert saved["speed"] == scene.DEFAULT_SPEED
