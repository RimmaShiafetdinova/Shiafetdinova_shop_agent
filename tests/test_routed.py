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


@pytest.mark.parametrize("question", [
    "Можно получить деньги обратно после первого занятия?",
    "Как получить средства назад?",
    "Возвращают ли оплату? Можно получить оплату обратно?",
    "Вернут мне деньги, если я уже начал обучение?",
])
def test_refund_reference_when_model_abstains(question):
    def abstain(*args, **kwargs):
        return {"choices": [{"message": {"content": "0"}}]}
    result = routed(question, Session(), abstain)
    assert "rules.md" in result["answer"]
    assert "Возврат" in result["answer"]
    assert result["trace"][-1]["fallback_section"] == "Возврат"
    assert not result["actions"]


def test_money_question_does_not_imply_refund():
    def abstain(*args, **kwargs):
        return {"choices": [{"message": {"content": "0"}}]}
    result = routed("Можно получить деньги за участие в конкурсе?", Session(), abstain)
    assert "## Возврат" not in result["answer"]
    assert not result["actions"]
