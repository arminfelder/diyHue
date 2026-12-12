"""services.mqtt._onLightMessage must tolerate null values from Zigbee2MQTT."""
from unittest.mock import MagicMock, patch

from test_mqtt_dedup import _import_mqtt, _setup_stubs


def _make_light():
    light = MagicMock()
    light.state = {"on": True, "bri": 100}
    return light


def _run(data):
    mqtt = _import_mqtt(_setup_stubs())
    light = _make_light()
    with patch.object(mqtt, "streamGroupEvent"):
        mqtt._onLightMessage(light, data)
    return light


def test_null_brightness_keeps_previous_bri():
    light = _run({"state": "ON", "brightness": None})
    assert light.state["bri"] == 100
    assert light.state["on"] is True


def test_null_brightness_emits_no_dimming_event():
    light = _run({"brightness": None})
    for call in light.genStreamEvent.call_args_list:
        assert "dimming" not in call.args[0]


def test_numeric_brightness_still_updates():
    light = _run({"brightness": 254})
    assert light.state["bri"] == 254
    light.genStreamEvent.assert_called_with({"dimming": {"brightness": 100.0}})


def test_rotary_null_step_size_uses_default():
    mqtt = _import_mqtt(_setup_stubs())
    details = mqtt._rotaryDetails({"action_step_size": None}, "brightness_step_up")
    assert details["rotary_step_size"] == 8


def test_rotary_numeric_step_size_kept():
    mqtt = _import_mqtt(_setup_stubs())
    details = mqtt._rotaryDetails({"action_step_size": 24}, "brightness_step_down")
    assert details["rotary_step_size"] == 24
    assert details["direction"] == "counter_clock_wise"
