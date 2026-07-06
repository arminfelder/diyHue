"""
Characterization tests for functions/rules.py (the v1 rules engine).

checkRuleConditions is exercised per-operator; rulesProcessor is exercised for
the trigger bookkeeping with Thread stubbed so no real HTTP/threads run.

functions.rules binds `bridgeConfig` at import, so we re-import the module and
overwrite that module global with our own config (same recipe as
test_behavior_instance).
"""
import sys
import types
from datetime import datetime
from unittest.mock import MagicMock

sys.path.insert(0, "BridgeEmulator")


class FakeDevice:
    def __init__(self, resource="sensors", id="1"):
        self._r, self._id = resource, id
        self.name = "dev"
        self.state = {}
        self.dxState = {}

    def getObjectPath(self):
        return {"resource": self._r, "id": self._id}


class FakeRule:
    def __init__(self, conditions, actions=None, status="enabled"):
        self.conditions = conditions
        self.actions = actions or []
        self.status = status
        self.name = "r"
        self.id_v1 = "1"
        self.lasttriggered = None
        self.timestriggered = 0


def _import_rules(cfg):
    # The autouse fixture evicts the configManager stub, so re-install one
    # before importing functions.rules (else the real module runs argparse
    # against pytest's argv and raises SystemExit).
    mod = types.ModuleType("configManager")
    bc = MagicMock()
    bc.yaml_config = cfg
    bc.save_config = MagicMock()
    mod.bridgeConfig = bc
    sys.modules["configManager"] = mod
    sys.modules.pop("functions.rules", None)
    import functions.rules as r
    r.bridgeConfig = cfg
    return r


def _cfg_with(device):
    return {
        "config": {},
        "rules": {},
        "sensors": {device._id: device} if device._r == "sensors" else {},
    }


def _check(rule, device, cfg=None):
    cfg = cfg or _cfg_with(device)
    r = _import_rules(cfg)
    return r.checkRuleConditions(rule, device, datetime.now())


def _cond(address, operator, value):
    return {"address": address, "operator": operator, "value": value}


# --- eq -------------------------------------------------------------------

def test_eq_true_matches_truthy_state():
    dev = FakeDevice(); dev.state["status"] = 1
    rule = FakeRule([_cond("/sensors/1/state/status", "eq", "true")])
    assert _check(rule, dev)[0] is True


def test_eq_true_fails_on_falsy_state():
    dev = FakeDevice(); dev.state["status"] = 0
    rule = FakeRule([_cond("/sensors/1/state/status", "eq", "true")])
    assert _check(rule, dev) == [False, 0]


def test_eq_numeric_match():
    dev = FakeDevice(); dev.state["status"] = 5
    rule = FakeRule([_cond("/sensors/1/state/status", "eq", "5")])
    assert _check(rule, dev)[0] is True


def test_eq_numeric_mismatch():
    dev = FakeDevice(); dev.state["status"] = 4
    rule = FakeRule([_cond("/sensors/1/state/status", "eq", "5")])
    assert _check(rule, dev) == [False, 0]


# --- gt / lt --------------------------------------------------------------

def test_gt_pass_and_fail():
    dev = FakeDevice(); dev.state["status"] = 20
    assert _check(FakeRule([_cond("/sensors/1/state/status", "gt", "10")]), dev)[0] is True
    dev.state["status"] = 5
    assert _check(FakeRule([_cond("/sensors/1/state/status", "gt", "10")]), dev) == [False, 0]


def test_lt_pass_and_fail():
    dev = FakeDevice(); dev.state["status"] = 5
    assert _check(FakeRule([_cond("/sensors/1/state/status", "lt", "10")]), dev)[0] is True
    dev.state["status"] = 20
    assert _check(FakeRule([_cond("/sensors/1/state/status", "lt", "10")]), dev) == [False, 0]


# --- dx -------------------------------------------------------------------

def test_dx_matches_when_state_changed_this_tick():
    dev = FakeDevice()
    now = datetime.now()
    dev.dxState["status"] = now
    rule = FakeRule([_cond("/sensors/1/state/status", "dx", "")])
    r = _import_rules(_cfg_with(dev))
    assert r.checkRuleConditions(rule, dev, now)[0] is True


def test_dx_fails_when_not_changed():
    dev = FakeDevice()
    dev.dxState["status"] = "some-old-time"
    rule = FakeRule([_cond("/sensors/1/state/status", "dx", "")])
    assert _check(rule, dev) == [False, 0]


# --- in / not in (time windows) ------------------------------------------

def test_in_all_day_window_does_not_reject():
    # all-day window includes 'now'; combined with a passing device condition
    # the rule fires.
    dev = FakeDevice(); dev.state["status"] = 1
    rule = FakeRule([
        _cond("/config/localtime", "in", "T00:00:00/T23:59:59"),
        _cond("/sensors/1/state/status", "eq", "true"),
    ])
    assert _check(rule, dev)[0] is True


def test_not_in_all_day_window_rejects():
    dev = FakeDevice(); dev.state["status"] = 1
    rule = FakeRule([_cond("/config/localtime", "not in", "T00:00:00/T23:59:59")])
    assert _check(rule, dev) == [False, 0]


# --- stable / unknown -----------------------------------------------------

def test_stable_operator_never_fires():
    dev = FakeDevice(); dev.state["status"] = 1
    assert _check(FakeRule([_cond("/sensors/1/state/status", "stable", "PT00:00:10")]), dev) == [False, 0]


def test_unknown_operator_does_not_satisfy():
    dev = FakeDevice(); dev.state["status"] = 1
    assert _check(FakeRule([_cond("/sensors/1/state/status", "bogus", "x")]), dev) == [False, 0]


# --- device not referenced -> [False] -------------------------------------

def test_device_not_found_returns_false_singleton():
    dev = FakeDevice(id="1")
    other = FakeDevice(id="2"); other.state["status"] = 1
    # condition targets sensor 2, but we process for device 1
    cfg = {"config": {}, "rules": {}, "sensors": {"2": other}}
    rule = FakeRule([_cond("/sensors/2/state/status", "eq", "true")])
    r = _import_rules(cfg)
    assert r.checkRuleConditions(rule, dev, datetime.now()) == [False]


# --- rulesProcessor -------------------------------------------------------

def test_rulesprocessor_triggers_enabled_matching_rule():
    dev = FakeDevice(); dev.state["status"] = 1
    rule = FakeRule([_cond("/sensors/1/state/status", "eq", "true")],
                    actions=[{"method": "PUT", "address": "/x", "body": {}}])
    cfg = {"config": {}, "rules": {"1": rule}, "sensors": {"1": dev}}
    r = _import_rules(cfg)
    # stub Thread so no real HTTP/thread runs
    r.Thread = lambda *a, **k: types.SimpleNamespace(start=lambda: None)

    r.rulesProcessor(dev, datetime.now())

    assert rule.timestriggered == 1
    assert rule.lasttriggered is not None


def test_rulesprocessor_skips_disabled_rule():
    dev = FakeDevice(); dev.state["status"] = 1
    rule = FakeRule([_cond("/sensors/1/state/status", "eq", "true")], status="disabled")
    cfg = {"config": {}, "rules": {"1": rule}, "sensors": {"1": dev}}
    r = _import_rules(cfg)
    r.Thread = lambda *a, **k: types.SimpleNamespace(start=lambda: None)

    r.rulesProcessor(dev, datetime.now())

    assert rule.timestriggered == 0
