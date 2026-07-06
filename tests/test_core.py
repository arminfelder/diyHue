"""Tests for functions/core.py — pure helpers, no module-global config capture."""
import sys

sys.path.insert(0, "BridgeEmulator")

from functions.core import nextFreeId, staticConfig, capabilities  # noqa: E402


def test_nextfreeid_first_free():
    assert nextFreeId({"lights": {}}, "lights") == "1"


def test_nextfreeid_skips_used():
    cfg = {"lights": {"1": object(), "2": object()}}
    assert nextFreeId(cfg, "lights") == "3"


def test_nextfreeid_fills_gap_from_one():
    # only "2" used -> "1" is the first free
    cfg = {"groups": {"2": object()}}
    assert nextFreeId(cfg, "groups") == "1"


def test_staticconfig_known_fields():
    cfg = staticConfig()
    assert cfg["modelid"] == "BSB002"
    assert cfg["zigbeechannel"] == 25
    assert cfg["factorynew"] is False


def test_capabilities_totals():
    caps = capabilities()
    assert caps["lights"]["total"] == 63
    assert caps["sensors"]["available"] == 240
    assert caps["streaming"]["channels"] == 20
    assert "Europe/Berlin" in caps["timezones"]["values"]
