"""
Characterization tests for the Light v2 write path:
  - Light.setV2State: v2->v1 translation + effects/dynamics/metadata handling
  - Light._groupedLightRollups: grouped_light cascade (owning groups + group 0)

Both are called unbound against a duck-typed self so we exercise the real
method bodies without constructing a full Light (whose __init__/__del__ emit
many stream events and need lightTypes/config wiring).
"""
import sys
import types
import weakref
from unittest.mock import MagicMock

sys.path.insert(0, "BridgeEmulator")


class FakeLight:
    """Weak-referenceable stand-in for a Light `self`."""
    def __init__(self):
        self.id_v1 = "1"
        self.id_v2 = "light-uuid-1"
        self.state = {"on": True, "bri": 100, "ct": 200, "xy": [0.1, 0.1],
                      "hue": 0, "sat": 0, "colormode": "ct"}
        self.dynamics = {"speed": 0.5, "status": "none"}
        self.effect = "no_effect"
        self.protocol_cfg = {}
        self.setv1_args = None
        self.streamed = None

    def setV1State(self, state, advertise=True):
        self.setv1_args = (dict(state), advertise)

    def genStreamEvent(self, v2State):
        self.streamed = v2State

    def getDevice(self):
        return {"id": "device-uuid-1"}


# --- setV2State -----------------------------------------------------------

def _call_setv2(fake, state):
    from HueObjects.Light import Light
    Light.setV2State(fake, state)


def test_setv2state_translates_core_state_to_v1():
    fake = FakeLight()
    _call_setv2(fake, {"on": {"on": True}, "dimming": {"brightness": 50},
                       "color_temperature": {"mirek": 300}})

    v1, advertise = fake.setv1_args
    assert v1["on"] is True
    assert v1["bri"] == int(50 * 2.54)   # 127
    assert v1["ct"] == 300
    assert advertise is False             # setV2State suppresses v1 re-advertise


def test_setv2state_emits_stream_event_with_v2_payload():
    fake = FakeLight()
    payload = {"on": {"on": False}}
    _call_setv2(fake, payload)
    assert fake.streamed == payload


def test_setv2state_effects_sets_effect_attr():
    fake = FakeLight()
    _call_setv2(fake, {"effects": {"effect": "candle"}})
    assert fake.effect == "candle"
    assert fake.setv1_args[0]["effect"] == "candle"


def test_setv2state_effects_v2_sets_effect_attr():
    fake = FakeLight()
    _call_setv2(fake, {"effects_v2": {"action": {"effect": "fire"}}})
    assert fake.effect == "fire"


def test_setv2state_dynamics_speed():
    fake = FakeLight()
    _call_setv2(fake, {"dynamics": {"speed": 0.9}})
    assert fake.dynamics["speed"] == 0.9


def test_setv2state_metadata_maps_to_v1():
    fake = FakeLight()
    _call_setv2(fake, {"metadata": {"name": "Desk", "archetype": "desk_lamp",
                                    "function": "decorative"}})
    v1 = fake.setv1_args[0]
    assert v1["name"] == "Desk"
    assert v1["archetype"] == "desk_lamp"
    assert v1["function"] == "decorative"


# --- _groupedLightRollups -------------------------------------------------

class FakeGroup:
    def __init__(self, id_v1, member_ref):
        self.id_v1 = id_v1
        self.id_v2 = "group-uuid-" + id_v1
        self.lights = [member_ref]


def _set_groups(groups):
    """Install a configManager stub whose yaml_config exposes `groups`.
    _groupedLightRollups reads sys.modules.get('configManager') directly, and
    the autouse fixture evicts configManager, so we (re)build it here."""
    mod = types.ModuleType("configManager")
    bc = MagicMock()
    bc.yaml_config = {"groups": groups}
    mod.bridgeConfig = bc
    sys.modules["configManager"] = mod


def _rollups(fake, v2State):
    from HueObjects.Light import Light
    return Light._groupedLightRollups(fake, v2State)


def test_rollups_no_groups_emits_bridge_home_only():
    # Need HueObjects.Light imported so configManager stub is live.
    from HueObjects.Light import Light  # noqa: F401
    _set_groups({})
    fake = FakeLight()

    rollups = _rollups(fake, {"on": {"on": True}})

    assert len(rollups) == 1
    assert rollups[0]["id_v1"] == "/groups/0"
    assert rollups[0]["type"] == "grouped_light"
    assert rollups[0]["on"] == {"on": True}
    assert rollups[0]["owner"]["rtype"] == "bridge_home"


def test_rollups_member_group_emitted():
    from HueObjects.Light import Light  # noqa: F401
    fake = FakeLight()
    grp = FakeGroup("5", weakref.ref(fake))
    _set_groups({"5": grp})

    rollups = _rollups(fake, {"on": {"on": False}})

    ids = {r["id"] for r in rollups}
    assert grp.id_v2 in ids
    member = next(r for r in rollups if r["id"] == grp.id_v2)
    assert member["on"] == {"on": False}


def test_rollups_group_zero_suppresses_extra_bridge_home():
    from HueObjects.Light import Light  # noqa: F401
    fake = FakeLight()
    grp0 = FakeGroup("0", weakref.ref(fake))  # group 0 present
    _set_groups({"0": grp0})

    rollups = _rollups(fake, {"on": {"on": True}})

    # Only the group-0 delta; no synthesized bridge_home extra.
    assert len(rollups) == 1
    assert rollups[0]["id_v1"] == "/groups/0"
