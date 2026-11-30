"""MAIN FIX N19c528 (MF-4, kit v31 ruling D5): every .claude/agents/*.md pins
its model and effort. The adjudicator rules, so opus at medium or higher; the
read-only verifier gets sonnet at low or medium."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "ops" / "fleet_kit" / "fleet_headless.py"
AGENTS = ROOT / ".claude" / "agents"


def _load():
    spec = importlib.util.spec_from_file_location("fleet_headless_mf4", KIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _front(name):
    text = (AGENTS / name).read_text(encoding="utf-8")
    head = text.split("---", 2)[1]
    keys = {}
    for line in head.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            keys[k.strip()] = v.strip()
    return keys


def test_no_mf4_warnings():
    assert _load().agent_pin_warnings(ROOT) == []


def test_adjudicator_is_opus_medium_or_higher():
    fm = _front("adjudicator.md")
    assert fm.get("model") == "opus"
    assert fm.get("effort") in ("medium", "high", "xhigh", "max")


def test_verifier_is_sonnet_low_or_medium():
    fm = _front("verifier.md")
    assert fm.get("model") == "sonnet"
    assert fm.get("effort") in ("low", "medium")
