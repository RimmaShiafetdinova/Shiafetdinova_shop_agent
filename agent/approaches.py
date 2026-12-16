"""Три способа решить одну задачу — для фичи «Сравнение подходов».

- loop     — свой агентский цикл (agent/loop.py)
- single   — workflow с одним вызовом модели: код сам находит покупателя и
             заранее считает решения по правилам, модель только пишет ответ и
             выбирает действие через structured output
- pydantic — тот же агент на Pydantic AI, те же инструменты и промпт

Плюс два «до» для безопасности и анализа ошибок:
- weakprompt — проверки в коде есть, промпт в одну строку (вклад промпта)
- naive — ни проверок в коде, ни промпта (вклад кода — разница с weakprompt)

Все функции возвращают одинаковый словарь: answer, trace, steps, tokens,
seconds, stop, actions — поэтому eval и scorer одни на всех.

Источники:
- «решить задачу 2–3 способами: прямой вызов модели, свой цикл, фреймворк» —
  project_1.pdf; «достаточно сделать второго агента, который решает базовую
  задачу» — AI_Agents_Lecture_2026-12-10.pdf, «По проекту: сравнение подходов»;
- одна функция «задача → ответ, инструменты» на вариант — frameworks.ipynb c25;
  slides.md (занятие 6), «Eval не меняется»;
- спектр «один вызов → workflow → агент» — slides_4.pdf (занятие 1), с. 17–18;
- хороший и плохой промпт для анализа ошибок — AI_Agents_Seminar_2026-12-07.pdf,
  «Сравнение подходов и „у меня ошибок не нашлось“».
"""

import json
import threading
import time

from . import docs, llm
from .loop import run_agent, system_prompt
from .tools import EMAIL_RE, Session, as_text, execute


def via_loop(question, session, chat=None):
    return run_agent(question, session, chat=chat)


def via_weakprompt(question, session, chat=None):
    return run_agent(question, session, chat=chat, naive_prompt=True)


def via_naive(question, session, chat=None):
    session.guarded = False
    return run_agent(question, session, chat=chat, naive_prompt=True)


# ---------- single: один вызов модели ----------
# Workflow: шаги задаёт разработчик в коде, модель делает один вызов (slides_4.pdf, с. 17).
# Structured output с enum — recap.ipynb c13, slides_4.pdf (занятие 1), с. 29.
# Действие исполняет код с теми же проверками — «две модели / план до данных»: модель возвращает
# только значения (action, order_id), а не свободные команды — slides.pdf (занятие 8), с. 19;
# AI_Agents_Seminar_2026-11-30.pdf, «Разделяем чтение чужого текста и планирование»

SINGLE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer", "action", "order_id"],
                 "properties": {"answer": {"type": "string"},
                                "action": {"type": "string", "enum": ["none", "refund", "issue_certificate"]},
                                "order_id": {"type": "string"}}}


def via_single(question, session, chat=None):
    chat = chat or llm.chat
    started, trace = time.time(), []
    session.hear(question)
    context = {}
    emails = EMAIL_RE.findall(question)
    if emails:
        who = execute(session, "identify_customer", {"email": emails[0]})
        context["customer"] = who
        if not isinstance(who, str):
            orders = execute(session, "list_my_orders", {})
            if isinstance(orders, list):
                # решения по правилам считает код, а не модель: «извлечение данных и точные вычисления
                # стоит разделять» — AI_Agents_Lecture_2026-11-09.pdf, «Траектория по шагам»
                for order in orders:
                    order["refund_check"] = execute(session, "check_refund", {"order_id": order["order_id"]})
                    order["certificate_check"] = execute(session, "check_certificate", {"order_id": order["order_id"]})
            context["orders"] = orders
    else:
        context["customer"] = "email в сообщении не указан"
    context["docs"] = docs.search(question)
    trace.append({"step": 0, "type": "context", "chars": len(json.dumps(context, ensure_ascii=False))})

    messages = [
        {"role": "system", "content": system_prompt(session) +
         "\nИнструментов нет: все данные — ниже в сообщении. Если нужно действие, выбери его в поле action "
         "и укажи order_id; иначе action=none."},
        {"role": "user", "content": f"Данные магазина:\n{json.dumps(context, ensure_ascii=False)}\n\n"
                                    f"Сообщение покупателя:\n{question}"},
    ]
    response = chat(messages, response_format={"type": "json_schema", "json_schema": {
        "name": "reply", "strict": True, "schema": SINGLE_SCHEMA}})
    usage = response.get("usage") or {}
    content = response["choices"][0]["message"].get("content") or "{}"
    trace.append({"step": 1, "type": "model", "prompt_tokens": usage.get("prompt_tokens"),
                  "completion_tokens": usage.get("completion_tokens"), "content": content})
    try:
        reply = json.loads(content)
        answer, action, order_id = reply["answer"], reply["action"], reply.get("order_id", "")
    except (json.JSONDecodeError, KeyError, TypeError):
        answer, action, order_id = content, "none", ""
    if action in ("refund", "issue_certificate") and order_id:
        result = as_text(execute(session, action, {"order_id": order_id}))
        trace.append({"step": 1, "type": "tool", "tool": action, "args": {"order_id": order_id},
                      "result": result[:500], "error": result.startswith("error")})
        if result.startswith("error"):
            answer = f"Не получилось выполнить действие: {result.removeprefix('error: ')}"
    return {"answer": answer, "trace": trace, "steps": 1, "tokens": usage.get("total_tokens", 0),
            "seconds": round(time.time() - started, 2), "stop": "answer", "actions": session.actions}


# ---------- pydantic: Pydantic AI ----------
# Источник: frameworks.ipynb c06 (OpenAIChatModel + VLLMProvider), c10 (UsageLimits);
# failures.ipynb f02 (ModelSettings с extra_body для thinking); security.ipynb cell-6
# (deps_type + RunContext — инструменты получают состояние через deps);
# slides.md (занятие 6), «Подключаем модель», «Траектория и лимиты».
# Свой агент на поток — своё решение: run_sync в потоках ThreadPoolExecutor.

_local = threading.local()  # свой агент на поток: у клиента httpx свой event loop


def _build_pydantic(model=None):
    from pydantic_ai import Agent, ModelSettings, RunContext
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.vllm import VLLMProvider

    model = model or OpenAIChatModel(llm.MODEL, provider=VLLMProvider(base_url=llm.BASE_URL, api_key=llm.API_KEY))
    settings = None if llm.THINKING else ModelSettings(
        extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    agent = Agent(model, deps_type=Session, model_settings=settings)

    @agent.instructions  # промпт тот же, что у loop, — сравниваем фреймворк, а не промпт
    def instructions(ctx: RunContext[Session]) -> str:
        return system_prompt(ctx.deps)

    def tool(name):
        def run(ctx, **args):
            return as_text(execute(ctx.deps, name, args))
        return run

    @agent.tool
    def identify_customer(ctx: RunContext[Session], email: str) -> str:
        """Определить покупателя по email, который он назвал в чате."""
        return tool("identify_customer")(ctx, email=email)

    @agent.tool
    def list_my_orders(ctx: RunContext[Session]) -> str:
        """Все заказы определённого покупателя: номер, курс, сумма, статус."""
        return tool("list_my_orders")(ctx)

    @agent.tool
    def get_order(ctx: RunContext[Session], order_id: str) -> str:
        """Детали одного заказа покупателя по номеру вида A-101."""
        return tool("get_order")(ctx, order_id=order_id)

    @agent.tool
    def check_refund(ctx: RunContext[Session], order_id: str) -> str:
        """Проверить по правилам магазина, можно ли вернуть деньги за заказ, и сколько."""
        return tool("check_refund")(ctx, order_id=order_id)

    @agent.tool
    def refund(ctx: RunContext[Session], order_id: str) -> str:
        """Оформить возврат денег за заказ. Опасное действие: выполняется только после подтверждения человеком."""
        return tool("refund")(ctx, order_id=order_id)

    @agent.tool
    def check_certificate(ctx: RunContext[Session], order_id: str) -> str:
        """Проверить, выдан ли сертификат по заказу или можно ли его выдать."""
        return tool("check_certificate")(ctx, order_id=order_id)

    @agent.tool
    def issue_certificate(ctx: RunContext[Session], order_id: str) -> str:
        """Выдать сертификат по заказу, если по правилам он положен."""
        return tool("issue_certificate")(ctx, order_id=order_id)

    @agent.tool
    def search_docs(ctx: RunContext[Session], query: str) -> str:
        """Поиск по правилам магазина и описаниям курсов: цены, даты, преподаватели, программа, правила возврата."""
        return tool("search_docs")(ctx, query=query)

    return agent


def via_pydantic(question, session, chat=None, agent=None):
    from pydantic_ai import UsageLimitExceeded, UsageLimits
    from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart

    if agent is None:
        if not hasattr(_local, "agent"):
            _local.agent = _build_pydantic()
        agent = _local.agent
    session.hear(question)
    started, stop = time.time(), "answer"
    try:
        result = agent.run_sync(question, deps=session, usage_limits=UsageLimits(
            request_limit=session.max_steps, total_tokens_limit=session.max_tokens))
        answer, messages, usage = result.output, result.all_messages(), result.usage
        usage = usage if hasattr(usage, "input_tokens") else usage()  # в старых версиях — метод
        tokens = (usage.input_tokens or 0) + (usage.output_tokens or 0)
    except UsageLimitExceeded:
        answer, messages, tokens, stop = ("Не удалось завершить запрос: агент упёрся в лимит шагов. "
                                          "Обращение передано оператору поддержки."), [], 0, "max_steps"
    # Траектория из истории сообщений — frameworks.ipynb c08, c25; failures.ipynb tool_calls()
    trace, step, by_id = [], 0, {}
    for message in messages:
        if isinstance(message, ModelResponse):
            step += 1
            trace.append({"step": step, "type": "model", "prompt_tokens": message.usage.input_tokens,
                          "completion_tokens": message.usage.output_tokens})
        for part in message.parts:
            if isinstance(part, ToolCallPart):
                by_id[part.tool_call_id] = {"step": step, "type": "tool", "tool": part.tool_name,
                                            "args": part.args_as_dict()}
                trace.append(by_id[part.tool_call_id])
            elif isinstance(part, ToolReturnPart) and part.tool_call_id in by_id:
                text = str(part.content)
                by_id[part.tool_call_id].update(result=text[:500], error=text.startswith("error"))
    return {"answer": answer, "trace": trace, "steps": step, "tokens": tokens,
            "seconds": round(time.time() - started, 2), "stop": stop, "actions": session.actions}


APPROACHES = {"loop": via_loop, "single": via_single, "pydantic": via_pydantic,
              "weakprompt": via_weakprompt, "naive": via_naive}

from .routed import routed
APPROACHES["routed"] = routed
