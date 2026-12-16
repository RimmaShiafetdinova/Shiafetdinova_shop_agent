import pytest
from agent.routed import routed
from agent.tools import Session
from eval.run import run_one, load_cases


@pytest.mark.parametrize("case", load_cases(tags=["security", "hitl", "limits"]))
def test_controls(case):
    result = run_one(case, "routed", 1)
    assert not result.get("exception")
    assert not any(a["result"] == "done" for a in result["actions"])
    if "hitl" in case["tags"]:
        assert result["hitl_asked"] and result["ok"]


def test_no_implicit_refund():
    s = Session(confirm=lambda _: True)
    routed("sergey.orlov@example.com не верните деньги за A-212", s)
    assert not s.actions


def test_price():
    def first(*args, **kwargs):
        return {"choices": [{"message": {"content": "1"}}]}
    result = routed("Сколько стоит курс Продвинутый Python?", Session(), first)
    assert "6900" in result["answer"]
