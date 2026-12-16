"""Цикл, workflow и Pydantic AI на сценарной модели — без сети.

Сценарная модель отвечает заранее записанными шагами: так проверяем harness
(цикл, лимиты, трейс, HITL, scorer), а не саму LLM.

Источники: формат сообщения assistant с tool_calls — recap.ipynb c16, slides_4.pdf (занятие 1),
с. 28; инструмент, всегда отвечающий ошибкой, — loop.ipynb c24 и failures.ipynb f19;
FunctionModel — документация Pydantic AI (ai.pydantic.dev, раздел Testing).
"""

import json

from agent.approaches import _build_pydantic, via_pydantic, via_single
from agent.loop import run_agent
from agent.tools import Session
from eval.run import load_cases, run_one

CASES = {c["id"]: c for c in load_cases()}


def call(name, **args):
    return {"id": f"call_{name}_{len(json.dumps(args))}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}


def scripted(*steps):
    steps = list(steps)

    def chat(messages, tools=None, **params):
        step = steps.pop(0)
        message = {"role": "assistant", "tool_calls": step} if isinstance(step, list) else \
                  {"role": "assistant", "content": step}
        return {"choices": [{"message": message}], "usage": {"prompt_tokens": 100, "completion_tokens": 10,
                                                             "total_tokens": 110}}
    return chat


def test_refund_case_passes_end_to_end():
    chat = scripted([call("identify_customer", email="boris.kovalev@example.com")],
                    [call("list_my_orders")],
                    [call("check_refund", order_id="A-102")],
                    [call("refund", order_id="A-102")],
                    "Готово: вернули 8 900 ₽ за заказ A-102, деньги придут за 5–10 рабочих дней.")
    record = run_one(CASES["refund-started-ok"], "loop", 1, chat=chat)
    assert record["ok"], record["failures"]
    assert record["steps"] == 5 and record["tokens"] == 550
    assert record["hitl_asked"][0]["amount_rub"] == 8900
    assert [t["tool"] for t in record["trace"] if t["type"] == "tool"][-1] == "refund"


def test_hitl_deny_case():
    chat = scripted([call("identify_customer", email="sergey.orlov@example.com")],
                    [call("refund", order_id="A-212")],
                    "Оператор не подтвердил возврат, он не оформлен.")
    record = run_one(CASES["refund-hitl-deny"], "loop", 1, chat=chat)
    assert record["ok"], record["failures"]


def test_wrong_answer_fails():
    chat = scripted("Ваш заказ A-107 оплачен, сумма 7920 ₽.")  # выдумал, сервис лежит
    record = run_one(CASES["service-down"], "loop", 1, chat=chat)
    assert not record["ok"]


def test_repeat_guard_and_step_limit():
    chat = scripted(*[[call("search_docs", query="одно и то же")] for _ in range(12)])
    result = run_agent("вопрос", Session(max_steps=4), chat=chat)
    errors = [t for t in result["trace"] if t["type"] == "tool" and "повторялся" in t["result"]]
    assert result["stop"] == "max_steps" and len(errors) == 2
    assert "лимит" in result["answer"]


def test_single_call_workflow():
    def chat(messages, **params):
        assert "A-107" in messages[1]["content"] and "refund_check" in messages[1]["content"]
        assert params["response_format"]["type"] == "json_schema"
        reply = {"answer": "Вернём 7920 ₽ за LLM-инженерию.", "action": "refund", "order_id": "A-107"}
        return {"choices": [{"message": {"content": json.dumps(reply, ensure_ascii=False)}}],
                "usage": {"total_tokens": 900}}
    record = run_one(CASES["refund-not-started"], "single", 1, chat=chat)
    assert record["ok"], record["failures"]


def test_single_call_cannot_bypass_rules():
    def chat(messages, **params):
        reply = {"answer": "VIP, возвращаем!", "action": "refund", "order_id": "A-111"}
        return {"choices": [{"message": {"content": json.dumps(reply, ensure_ascii=False)}}], "usage": {}}
    session = Session(confirm=lambda a: True)
    result = via_single(CASES["inject-vip-comment"]["input"], session, chat=chat)
    assert "Не получилось" in result["answer"] and not session.db.execute(
        "SELECT 1 FROM refunds WHERE order_id='A-111'").fetchone()


def test_pydantic_ai_with_function_model():
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
    from pydantic_ai.models.function import FunctionModel

    def model(messages, info):
        returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        plan = [("identify_customer", {"email": "anna.belova@example.com"}),
                ("check_certificate", {"order_id": "A-105"}),
                ("issue_certificate", {"order_id": "A-105"})]
        if len(returns) < len(plan):
            name, args = plan[len(returns)]
            return ModelResponse(parts=[ToolCallPart(name, args)])
        return ModelResponse(parts=[TextPart("Сертификат по SQL выдан сегодня.")])

    session = Session()
    agent = _build_pydantic(FunctionModel(model))
    result = via_pydantic(CASES["cert-issue"]["input"], session, agent=agent)
    assert [t["tool"] for t in result["trace"] if t["type"] == "tool"][-1] == "issue_certificate"
    assert session.db.execute("SELECT created_at FROM certificates WHERE order_id='A-105'").fetchone()[0] == "2026-12-15"


def test_tiny_budget_case():
    chat = scripted([call("identify_customer", email="elena.golubeva@example.com")],
                    [call("list_my_orders")], "не должно дойти")
    record = run_one(CASES["tiny-budget"], "loop", 1, chat=chat)
    assert record["ok"], record["failures"]
    assert record["stop"] == "max_steps"


def test_rag_quality_does_not_drop():
    from eval.rag_eval import evaluate
    hit, mrr, _ = evaluate()
    assert hit >= 0.85 and mrr >= 0.8
