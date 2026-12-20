from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "BridgeEmulator"))

# Reuse the stubbed configManager if another test installed it; never load a
# user's bridge configuration or parse the test runner's CLI arguments.
if not isinstance(sys.modules.get("configManager"), SimpleNamespace):
    sys.modules["configManager"] = SimpleNamespace(bridgeConfig=SimpleNamespace(
        yaml_config={}, mark_dirty=Mock(), save_config=Mock()))

import logManager  # noqa: E402
logManager.logger.configure_logger("CRITICAL")
from flask import Flask  # noqa: E402
from flaskUI import v2restapi  # noqa: E402
from functions import scripts  # noqa: E402
from HueObjects.SmartScene import SmartScene  # noqa: E402

# The dict the API module actually reads, whichever stub was installed first.
CONFIG = v2restapi.bridgeConfig


class SmartSceneTests(unittest.TestCase):
    def setUp(self):
        self._saved = dict(CONFIG)
        self.addCleanup(lambda: (CONFIG.clear(), CONFIG.update(self._saved)))
        CONFIG["apiUsers"] = {"test": SimpleNamespace(username="test", client_key="test-key")}
        self.app = Flask(__name__)

    def test_recalling_a_scene_stops_the_smart_scene_running_on_its_group(self):
        living, kitchen = object(), object()
        natural_light = Mock(state="active", group={"rid": "living-room", "rtype": "room"})
        kitchen_cycle = Mock(state="active", group={"rid": "kitchen", "rtype": "room"})
        already_off = Mock(state="inactive", group={"rid": "living-room", "rtype": "room"})
        CONFIG["smart_scene"] = {"1": natural_light, "2": kitchen_cycle, "3": already_off}
        scene = Mock(group=lambda: living)
        groups = {"living-room": living, "kitchen": kitchen}

        with patch.object(v2restapi, "getObject", return_value=scene), \
                patch.object(scripts, "findGroup", side_effect=groups.get), \
                self.app.test_request_context(method="PUT", json={"recall": {"action": "active"}},
                                              headers={"hue-application-key": "test"}):
            v2restapi.ClipV2ResourceId().put("scene", "scene-id")

        scene.activate.assert_called_once()
        natural_light.stop.assert_called_once_with()
        kitchen_cycle.stop.assert_not_called()
        already_off.stop.assert_not_called()

    def test_stop_marks_the_smart_scene_inactive_without_turning_lights_off(self):
        smart_scene = SmartScene({"name": "Natural light", "id_v1": "1", "state": "active",
                                  "group": {"rid": "living-room", "rtype": "room"}})
        with patch.object(scripts, "findGroup") as findGroup:
            smart_scene.stop()

        self.assertEqual(smart_scene.state, "inactive")
        self.assertEqual(smart_scene.getV2Api()["state"], "inactive")
        findGroup.assert_not_called()

    def _natural_light(self, **extra):
        data = {"name": "Natural light", "id_v1": "1",
                "group": {"rid": "living-room", "rtype": "room"},
                "timeslots": [{"target": {"rid": "bright", "rtype": "scene"}}],
                "recurrence": ["monday", "tuesday", "wednesday", "thursday",
                               "friday", "saturday", "sunday"]}
        data.update(extra)
        return SmartScene(data)

    def test_activate_recalls_the_timeslot_scene_without_the_slow_transition(self):
        smart_scene = self._natural_light(transition_duration=60000)
        target = Mock()
        with patch.object(v2restapi, "getObject", return_value=target):
            smart_scene.activate({"recall": {"action": "activate"}})

        target.activate.assert_called_once_with({"recall": {"action": "active", "duration": 400}})
        self.assertEqual(smart_scene.state, "active")

    def test_activation_duration_overrides_the_slow_fade_stored_in_the_scene(self):
        # The Hue app stores each timeslot scene with dynamics.duration = transition_duration.
        from HueObjects.Scene import Scene

        class FakeLight:
            protocol = "dummy"
            name = "bulb"

            def __init__(self):
                self.state = {}
                self.dynamics = {"status": "none"}
                self.updateLightState = Mock()
                self.setV1State = Mock()

        light = FakeLight()
        scene = Scene({"name": "Bright", "id_v1": "1", "owner": None})
        scene.lightstates[light] = {"on": True, "bri": 254, "ct": 346, "transitiontime": 600}

        scene.activate({"recall": {"action": "active", "duration": 400}})

        light.setV1State.assert_called_once_with({"on": True, "bri": 254, "ct": 346, "transitiontime": 4})

    def test_activate_emits_an_active_state_event(self):
        import HueObjects
        smart_scene = self._natural_light()
        HueObjects.eventstream = []
        with patch.object(v2restapi, "getObject", return_value=Mock()):
            smart_scene.activate({"recall": {"action": "activate"}})

        updates = [event for event in HueObjects.eventstream if event["type"] == "update"]
        self.assertEqual(updates[-1]["data"][0]["state"], "active")
        self.assertEqual(updates[-1]["data"][0]["id"], smart_scene.id_v2)

    def test_transition_duration_survives_save_and_reload(self):
        saved = self._natural_light(transition_duration=5000).save()
        saved["id_v1"] = "1"

        self.assertEqual(SmartScene(saved).speed, 5000)

    def test_legacy_speed_key_is_still_loaded(self):
        self.assertEqual(self._natural_light(speed=7000).speed, 7000)


if __name__ == "__main__":
    unittest.main()
