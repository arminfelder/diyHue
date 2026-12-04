"""
Characterization tests for functions/scripts.py (v2 behavior-script engine).

findGroup/findScene are lookup helpers over the module-global bridgeConfig;
triggerScript dispatches by script_id. We inject a configManager stub (the
autouse fixture evicts it) and stub sleep so timed branches run instantly.
"""
import sys
import types
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, "BridgeEmulator")


def _import_scripts(cfg):
    mod = types.ModuleType("configManager")
    bc = MagicMock()
    bc.yaml_config = cfg
    mod.bridgeConfig = bc
    sys.modules["configManager"] = mod
    sys.modules.pop("functions.scripts", None)
    import functions.scripts as s
    s.bridgeConfig = cfg
    s.sleep = lambda *a, **k: None  # never actually block
    return s


class FakeGroup:
    def __init__(self, room_id="room-1", zone_id="zone-1", type="Room"):
        self.type = type
        self.name = "grp"
        self._room = {"id": room_id}
        self._zone = {"id": zone_id}
        self.actions = []

    def getV2Room(self):
        return self._room

    def getV2Zone(self):
        return self._zone

    def setV1Action(self, state=None, scene=None):
        self.actions.append(state)


# --- findGroup ------------------------------------------------------------

def test_findgroup_matches_room_id():
    grp = FakeGroup(room_id="abc")
    s = _import_scripts({"groups": {"1": grp}, "scenes": {}})
    assert s.findGroup("abc") is grp


def test_findgroup_matches_zone_id():
    grp = FakeGroup(zone_id="zzz", type="Zone")
    s = _import_scripts({"groups": {"1": grp}, "scenes": {}})
    assert s.findGroup("zzz") is grp


def test_findgroup_skips_entertainment():
    grp = FakeGroup(room_id="abc", type="Entertainment")
    s = _import_scripts({"groups": {"1": grp}, "scenes": {}})
    assert s.findGroup("abc") is False


def test_findgroup_not_found():
    s = _import_scripts({"groups": {}, "scenes": {}})
    assert s.findGroup("nope") is False


# --- findScene ------------------------------------------------------------

def test_findscene_matches_room_scene():
    grp = FakeGroup(room_id="room-1")

    class FakeScene:
        id_v2 = "scene-1"
        def group(self):
            return grp

    s = _import_scripts({"groups": {}, "scenes": {"1": FakeScene()}})
    element = {"group": {"rtype": "room", "rid": "room-1"},
              "recall": {"rid": "scene-1"}}
    assert s.findScene(element).id_v2 == "scene-1"


def test_findscene_no_match_returns_false():
    grp = FakeGroup(room_id="room-1")

    class FakeScene:
        id_v2 = "scene-1"
        def group(self):
            return grp

    s = _import_scripts({"groups": {}, "scenes": {"1": FakeScene()}})
    element = {"group": {"rtype": "room", "rid": "other-room"},
              "recall": {"rid": "scene-1"}}
    assert s.findScene(element) is False


# --- behaviorScripts ------------------------------------------------------

def test_behaviorscripts_lists_known_scripts():
    s = _import_scripts({"groups": {}, "scenes": {}})
    scripts = s.behaviorScripts()
    ids = {x["id"] for x in scripts}
    assert "e73bc72d-96b1-46f8-aa57-729861f80c78" in ids  # Countdown Timer
    assert "7e571ac6-f363-42e1-809a-4cbf6523ed72" in ids  # Go to sleep
    assert all(x["type"] == "behavior_script" for x in scripts)


# --- triggerScript dispatch ----------------------------------------------

def test_triggerscript_go_to_sleep_turns_off_group():
    grp = FakeGroup()
    s = _import_scripts({"groups": {}, "scenes": {}})
    s.findGroup = lambda rid: grp

    bi = SimpleNamespace(
        script_id="7e571ac6-f363-42e1-809a-4cbf6523ed72",
        name="sleep",
        active=True,
        configuration={
            "where": [{"group": {"rid": "room-1"}}],
            "fade_out_duration": {"seconds": 0},
            "end_state": "turn_off",
        },
    )

    s.triggerScript(bi)

    assert bi.active is False
    assert {"on": False} in grp.actions       # end_state turn_off applied
    assert {"ct": 500} in grp.actions         # sleep routine dims to warm
