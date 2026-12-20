"""Switch slot actions that the real bridge supports besides scene recall.

The action names are the values that the Hue app writes into the behavior_instance configuration.
"""
import uuid
from datetime import datetime
from unittest.mock import MagicMock, patch

from test_behavior_instance import TestCheckBehaviorInstancesSwitch


def _time_based(action):
    return {"time_based_extended": {
        "with_off": {"enabled": False},
        "slots": [{"start_time": {"hour": 0, "minute": 0}, "actions": [{"action": action}]}],
    }}


def _run(action_cfg, any_on=False, buttonevent=1002, presses=1):
    bi_mod, sensor, group = TestCheckBehaviorInstancesSwitch()._setup(buttonevent, action_cfg, any_on)
    scenes = []
    bi_mod.callScene = lambda sid: scenes.append(sid)
    with patch("functions.behavior_instance.datetime") as mock_dt:
        mock_dt.now.return_value = datetime(2026, 1, 1, 10, 0, 0)
        for _ in range(presses):
            bi_mod.checkBehaviorInstances(sensor)
    return bi_mod, sensor, group, scenes


class TestTimeSlotEnumActions:
    def test_last_on_turns_group_on(self):
        _, _, group, scenes = _run(_time_based("last_on"))
        group.setV1Action.assert_called_once_with({"on": True})
        assert scenes == []

    def test_all_off_turns_group_off(self):
        _, _, group, _ = _run(_time_based("all_off"), any_on=True)
        group.setV1Action.assert_called_once_with({"on": False})

    def test_do_nothing_does_nothing(self):
        _, _, group, scenes = _run(_time_based("do_nothing"))
        group.setV1Action.assert_not_called()
        assert scenes == []

    def test_home_off_turns_bridge_home_off(self):
        home = MagicMock()
        bi_mod, sensor, group = TestCheckBehaviorInstancesSwitch()._setup(1002, _time_based("home_off"))
        bi_mod.bridgeConfig["groups"]["0"] = home
        bi_mod.checkBehaviorInstances(sensor)
        home.setV1Action.assert_called_once_with({"on": False})

    def test_dim_alternate_flips_direction(self):
        bi_mod, sensor, group = TestCheckBehaviorInstancesSwitch()._setup(1002, _time_based("dim_alternate"), True)
        bi_mod.checkBehaviorInstances(sensor)
        bi_mod.checkBehaviorInstances(sensor)
        incs = [c.args[0]["bri_inc"] for c in group.setV1Action.call_args_list]
        assert incs == [30, -30]


class TestTimeSlotRecallTypes:
    def test_smart_scene_is_activated(self):
        rid = str(uuid.uuid4())
        smart = MagicMock()
        smart.id_v2 = rid
        bi_mod, sensor, group = TestCheckBehaviorInstancesSwitch()._setup(
            1002, _time_based({"recall": {"rtype": "smart_scene", "rid": rid}}))
        bi_mod.bridgeConfig["smart_scene"] = {"1": smart}
        bi_mod.checkBehaviorInstances(sensor)
        smart.activate.assert_called_once_with({"recall": {"action": "activate"}})

    def test_recipe_is_skipped_without_error(self):
        _, _, group, scenes = _run(_time_based({"recall": {"rtype": "recipe", "rid": str(uuid.uuid4())}}))
        group.setV1Action.assert_not_called()
        assert scenes == []

    def test_scene_still_recalled(self):
        rid = str(uuid.uuid4())
        _, _, _, scenes = _run(_time_based({"recall": {"rtype": "scene", "rid": rid}}))
        assert scenes == [rid]


class TestRecallSingleExtendedWithOff:
    def _cfg(self, rid, with_off):
        return {"recall_single_extended": {
            "actions": [{"action": {"recall": {"rtype": "scene", "rid": rid}}}],
            "with_off": {"enabled": with_off},
        }}

    def test_with_off_recalls_on_the_first_press_when_on(self):
        rid = str(uuid.uuid4())
        _, _, group, scenes = _run(self._cfg(rid, True), any_on=True)
        assert scenes == [rid]
        group.setV1Action.assert_not_called()

    def test_with_off_turns_off_when_the_same_button_is_pressed_again(self):
        rid = str(uuid.uuid4())
        _, _, group, scenes = _run(self._cfg(rid, True), any_on=True, presses=2)
        assert scenes == [rid]
        group.setV1Action.assert_called_once_with({"on": False})

    def test_with_off_recalls_when_off(self):
        rid = str(uuid.uuid4())
        _, _, group, scenes = _run(self._cfg(rid, True), any_on=False)
        assert scenes == [rid]

    def test_without_with_off_recalls_when_on(self):
        rid = str(uuid.uuid4())
        _, _, group, scenes = _run(self._cfg(rid, False), any_on=True)
        assert scenes == [rid]
        group.setV1Action.assert_not_called()

    def test_last_on_enum_in_actions(self):
        _, _, group, _ = _run({"recall_single_extended": {"actions": [{"action": "last_on"}]}})
        group.setV1Action.assert_called_once_with({"on": True})
