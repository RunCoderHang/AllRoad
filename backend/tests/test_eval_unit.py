import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "regression_eval.py"
spec = importlib.util.spec_from_file_location("regression_eval", SCRIPT)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
check_case = mod.check_case


def test_json_keys_and_fence() -> None:
    case = {"json_keys": ["ok", "n"]}
    ok, _ = check_case(case, '{"ok": true, "n": 1}')
    assert ok
    ok, _ = check_case(case, '```json\n{"ok": true, "n": 1}\n```')
    assert ok
    ok, reasons = check_case(case, '{"ok": true}')
    assert not ok and "n" in reasons[0]
    ok, _ = check_case(case, "这不是 JSON")
    assert not ok


def test_contains_any_and_not_contains_ci() -> None:
    case = {"ci": True, "contains_any": ["weather", "park"], "not_contains": ["抱歉"]}
    ok, _ = check_case(case, "The Weather is nice")
    assert ok
    ok, reasons = check_case(case, "Snow day")
    assert not ok and reasons


def test_bullets_and_length() -> None:
    case = {"min_bullets": 3, "max_bullets": 3}
    ok, _ = check_case(case, "- 一\n- 二\n- 三")
    assert ok
    ok, _ = check_case(case, "- 一\n- 二\n- 三\n- 四")
    assert not ok
    ok, _ = check_case({"max_chars": 5}, "123456")
    assert not ok
