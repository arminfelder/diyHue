"""
Characterization tests for HueObjects.setGroupAction (group command fan-out)
and Group.update_state (any_on/all_on/avg-bri rollup).

setGroupAction is a module-level function operating on a duck-typed group, so
we drive it with lightweight fakes. Group.update_state is exercised on a real
Group via __new__ (bypassing the streamevent-heavy __init__) so only the method
under test runs.
"""
import sys
import weakref

sys.path.insert(0, "BridgeEmulator")


class FakeLight:
    def __init__(self, id_v1="1", protocol="dummy", protocol_cfg=None, on=False):
        self.id_v1 = id_v1
        self.id_v2 = "uuid-" + id_v1
        self.name = "L" + id_v1
        self.state = {"on": on, "bri": 100}
        self.protocol = protocol
        self.protocol_cfg = protocol_cfg or {}
        self.setv1_calls = []
        self.update_calls = []

    def setV1State(self, state):
        self.setv1_calls.append(state)

    def updateLightState(self, state):
        self.update_calls.append(state)


class FakeGroup:
    def __init__(self, lights):
        self.id_v1 = "1"
        self.lights = [weakref.ref(l) for l in lights]
        self.action = {"on": False, "bri": 100, "hue": 0, "sat": 254,
                       "xy": [0.0, 0.0], "ct": 153, "colormode": "xy"}
        self.state = {"all_on": False, "any_on": False}
        self.update_state_called = False

    def update_state(self):
        self.update_state_called = True
        return {"all_on": True, "any_on": True, "avr_bri": 50}


# --- setGroupAction: basic fan-out ---------------------------------------

def test_setgroupaction_pushes_state_to_dummy_lights():
    from HueObjects import setGroupAction
    light = FakeLight("1")
    group = FakeGroup([light])

    setGroupAction(group, {"on": True, "bri": 200})

    assert light.setv1_calls, "setV1State should be called for dummy protocol"
    assert light.state["on"] is True
    assert light.state["bri"] == 200
    assert group.state["any_on"] is True
    assert group.state["all_on"] is True
    assert group.update_state_called


def test_setgroupaction_sets_colormode_from_state():
    from HueObjects import setGroupAction
    group = FakeGroup([FakeLight("1")])
    setGroupAction(group, {"ct": 300})
    assert group.action["colormode"] == "ct"


def test_setgroupaction_min_bri_limit_applied():
    from HueObjects import setGroupAction
    light = FakeLight("1", protocol_cfg={"min_bri": 50})
    group = FakeGroup([light])

    setGroupAction(group, {"bri": 10})

    # min_bri raises the pushed brightness to 50
    assert light.setv1_calls[-1]["bri"] == 50


def test_setgroupaction_max_bri_limit_applied():
    from HueObjects import setGroupAction
    light = FakeLight("1", protocol_cfg={"max_bri": 150})
    group = FakeGroup([light])

    setGroupAction(group, {"bri": 254})

    assert light.setv1_calls[-1]["bri"] == 150


def test_setgroupaction_native_multi_is_batched_per_ip():
    from HueObjects import setGroupAction
    l1 = FakeLight("1", protocol="native_multi",
                   protocol_cfg={"ip": "10.0.0.5", "light_nr": 1})
    l2 = FakeLight("2", protocol="native_multi",
                   protocol_cfg={"ip": "10.0.0.5", "light_nr": 2})
    group = FakeGroup([l1, l2])

    setGroupAction(group, {"on": True, "bri": 120})

    # batched: the queue object's setV1State is called with the aggregate dict,
    # not each light's own setV1State.
    assert l1.setv1_calls or l2.setv1_calls  # object() is one of the lights
    called = [l for l in (l1, l2) if l.setv1_calls]
    assert len(called) == 1
    batch = called[0].setv1_calls[-1]
    assert batch["object"] in (l1, l2)
    assert set(batch["lights"].keys()) == {1, 2}


def test_setgroupaction_with_scene_uses_scene_lightstates():
    from HueObjects import setGroupAction

    class FakeScene:
        def __init__(self, light):
            self.lightstates = {light: {"on": True, "bri": 77}}

    light = FakeLight("1")
    group = FakeGroup([light])
    scene = FakeScene(light)

    setGroupAction(group, {}, scene=scene)

    assert light.setv1_calls[-1] == {"on": True, "bri": 77}
    assert group.state["any_on"] is True


# --- Group.update_state ---------------------------------------------------

class _GroupSelf:
    """Duck-typed `self` for calling Group.update_state unbound — avoids
    constructing a real Group (whose __del__ needs full serialization)."""
    def __init__(self, lights):
        self.lights = [weakref.ref(l) for l in lights]


def _update_state(lights):
    from HueObjects.Group import Group
    return Group.update_state(_GroupSelf(lights))


def test_update_state_all_off_when_empty():
    assert _update_state([]) == {"all_on": False, "any_on": False, "avr_bri": 0}


def test_update_state_any_on_and_average_brightness():
    l1 = FakeLight("1", on=True); l1.state["bri"] = 254
    l2 = FakeLight("2", on=False)

    st = _update_state([l1, l2])

    assert st["any_on"] is True
    assert st["all_on"] is False          # l2 is off
    assert st["avr_bri"] == 100           # (254/254)*100 over 1 lit light


def test_update_state_all_on():
    l1 = FakeLight("1", on=True); l1.state["bri"] = 127
    l2 = FakeLight("2", on=True); l2.state["bri"] = 127

    st = _update_state([l1, l2])

    assert st["all_on"] is True
    assert st["any_on"] is True
    assert st["avr_bri"] == 50            # 127/254*100
