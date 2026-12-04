"""v1 rules engine: ddx re-check and failing conditions."""
from datetime import datetime
from types import SimpleNamespace

import pytest


@pytest.fixture()
def rules(app_client, monkeypatch):
    import functions.rules as rules_module
    monkeypatch.setattr(rules_module, "sleep", lambda seconds: None)
    return rules_module


def _device(resource="sensors", object_id="1"):
    return SimpleNamespace(
        getObjectPath=lambda: {"resource": resource, "id": object_id},
        name="probe", id_v1=object_id)


def _rule(conditions, actions=None):
    return SimpleNamespace(name="probe", id_v1="1", conditions=conditions,
                           actions=actions or [], lasttriggered="none", timestriggered=0)


def test_ddx_rule_fires_after_delay(rules, bridge_cfg, monkeypatch):
    now = datetime.now()
    bridge_cfg["sensors"]["1"] = SimpleNamespace(
        state={"presence": False}, dxState={"presence": now})
    rule = _rule(
        [{"address": "/sensors/1/state/presence", "operator": "eq", "value": "false"},
         {"address": "/sensors/1/state/presence", "operator": "ddx", "value": "PT00:00:02"}],
        [{"method": "PUT", "address": "/groups/1/action", "body": {"on": False}}])
    sent = []
    monkeypatch.setattr(rules.requests, "put", lambda url, **kwargs: sent.append(url))

    first_check = rules.checkRuleConditions(rule, _device(), now)
    assert first_check[0] is True and first_check[1] == 2

    rules.ddxRecheck(rule, _device(), now, first_check[1], first_check[2])

    assert sent == ["http://localhost/api/local/groups/1/action"]
    assert rule.timestriggered == 1


def test_condition_that_raises_does_not_satisfy_rule(rules, bridge_cfg):
    bridge_cfg["sensors"]["1"] = SimpleNamespace(state={}, dxState={})
    rule = _rule([{"address": "/sensors/1/state/missing", "operator": "eq", "value": "true"}])
    assert rules.checkRuleConditions(rule, _device(), datetime.now())[0] is False


def test_group_action_condition_reads_action_not_state(rules, bridge_cfg):
    now = datetime.now()
    bridge_cfg["sensors"]["1"] = SimpleNamespace(
        state={"buttonevent": 2002}, dxState={"lastupdated": now})
    bridge_cfg["groups"]["1"] = SimpleNamespace(
        state={"any_on": True}, action={"bri": 10})
    conditions = [
        {"address": "/sensors/1/state/lastupdated", "operator": "dx"},
        {"address": "/groups/1/action/bri", "operator": "gt", "value": "50"},
    ]
    assert rules.checkRuleConditions(_rule(conditions), _device(), now)[0] is False

    bridge_cfg["groups"]["1"].action["bri"] = 200
    assert rules.checkRuleConditions(_rule(conditions), _device(), now)[0] is True


def test_sensor_config_condition_reads_config(rules, bridge_cfg):
    now = datetime.now()
    bridge_cfg["sensors"]["1"] = SimpleNamespace(
        state={"presence": True}, config={"on": False}, dxState={"presence": now})
    conditions = [
        {"address": "/sensors/1/state/presence", "operator": "dx"},
        {"address": "/sensors/1/config/on", "operator": "eq", "value": "true"},
    ]
    assert rules.checkRuleConditions(_rule(conditions), _device(), now)[0] is False


def _ddx_setup(bridge_cfg, now):
    bridge_cfg["sensors"]["1"] = SimpleNamespace(
        state={"presence": False}, dxState={"presence": now})
    return _rule(
        [{"address": "/sensors/1/state/presence", "operator": "eq", "value": "false"},
         {"address": "/sensors/1/state/presence", "operator": "ddx", "value": "PT00:00:02"}],
        [{"method": "PUT", "address": "/groups/1/action", "body": {"on": False}},
         {"method": "POST", "address": "/schedules", "body": {}}])


def test_ddx_rule_runs_put_and_post_actions(rules, bridge_cfg, monkeypatch):
    now = datetime.now()
    rule = _ddx_setup(bridge_cfg, now)
    sent = []
    monkeypatch.setattr(rules.requests, "put", lambda url, **kwargs: sent.append(("PUT", url)))
    monkeypatch.setattr(rules.requests, "post", lambda url, **kwargs: sent.append(("POST", url)))

    rules.ddxRecheck(rule, _device(), now, 2, ["", "sensors", "1", "state", "presence"])

    assert sent == [("PUT", "http://localhost/api/local/groups/1/action"),
                    ("POST", "http://localhost/api/local/schedules")]


def test_ddx_rule_does_not_fire_when_other_condition_fails_after_delay(rules, bridge_cfg, monkeypatch):
    now = datetime.now()
    rule = _ddx_setup(bridge_cfg, now)
    bridge_cfg["sensors"]["1"].state["presence"] = True
    sent = []
    monkeypatch.setattr(rules.requests, "put", lambda url, **kwargs: sent.append(url))

    rules.ddxRecheck(rule, _device(), now, 2, ["", "sensors", "1", "state", "presence"])

    assert sent == []
    assert rule.timestriggered == 0


def test_ddx_rule_is_canceled_when_sensor_changes_during_delay(rules, bridge_cfg, monkeypatch):
    now = datetime.now()
    rule = _ddx_setup(bridge_cfg, now)
    bridge_cfg["sensors"]["1"].dxState["presence"] = datetime(2000, 1, 1)
    sent = []
    monkeypatch.setattr(rules.requests, "put", lambda url, **kwargs: sent.append(url))

    rules.ddxRecheck(rule, _device(), now, 2, ["", "sensors", "1", "state", "presence"])

    assert sent == []


def test_ddx_condition_fails_first_check_when_sensor_did_not_change_now(rules, bridge_cfg):
    now = datetime.now()
    rule = _ddx_setup(bridge_cfg, datetime(2000, 1, 1))
    assert rules.checkRuleConditions(rule, _device(), now)[0] is False


def test_unknown_operator_still_does_not_satisfy_rule(rules, bridge_cfg):
    now = datetime.now()
    bridge_cfg["sensors"]["1"] = SimpleNamespace(state={"status": 0}, dxState={"status": now})
    rule = _rule([{"address": "/sensors/1/state/status", "operator": "bogus", "value": "1"}])
    assert rules.checkRuleConditions(rule, _device(), now)[0] is False


@pytest.mark.parametrize("operator,value,expected", [
    ("eq", "5", True), ("eq", "6", False),
    ("gt", "4", True), ("gt", "5", False),
    ("lt", "6", True), ("lt", "5", False),
])
def test_numeric_operators_read_sensor_state(rules, bridge_cfg, operator, value, expected):
    now = datetime.now()
    bridge_cfg["sensors"]["1"] = SimpleNamespace(state={"status": 5}, dxState={"status": now})
    rule = _rule([{"address": "/sensors/1/state/status", "operator": operator, "value": value}])
    assert rules.checkRuleConditions(rule, _device(), now)[0] is expected
