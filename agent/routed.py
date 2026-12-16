"""Проверяемая последовательность операций и поиск с выбором раздела моделью."""
import re
import time
from . import llm
from .tools import EMAIL_RE, execute, as_text


# Синонимы применяются только к поиску справки, без вызова платёжных операций.
MONEY_BACK = re.compile(
    r"\b(?:деньг(?:и|ами)|денег|средств(?:а)?|оплату|сумму)\s+(?:назад|обратно)\b"
    r"|\b(?:вернут(?:ь|ся)?|возвраща\w*|возмест\w*)\s+(?:мне\s+)?(?:деньги|оплату|средства)\b",
    re.IGNORECASE,
)


class BudgetReached(Exception):
    pass


def routed(question, session, chat=None):
    started = time.monotonic()
    trace, tokens = [], 0
    session.hear(question)
    text = question.lower()

    def budget():
        if (len(trace) >= session.max_steps or tokens >= session.max_tokens
                or time.monotonic() - started >= session.max_seconds):
            raise BudgetReached

    def call(name, **args):
        budget()
        value = execute(session, name, args)
        trace.append(dict(step=len(trace)+1, type="tool", tool=name, args=args,
                          result=as_text(value)[:500], error=isinstance(value, str)))
        return value

    def reference():
        nonlocal tokens
        topic = "Возврат" if MONEY_BACK.search(question) else None
        query = f"{topic} {question}" if topic else question
        hits = call("search_docs", query=query)
        if not isinstance(hits, list):
            return "В документах магазина нет данных по этому вопросу. Напишите на support@example.com."
        budget()
        titles = [h["section"] for h in hits]
        response = (chat or llm.chat)([
            {"role": "system", "content": "Выбери раздел для ответа. Верни только номер с 1. Если нет подходящего, верни 0."},
            {"role": "user", "content": str(list(enumerate(titles, 1))) + "\n" + question}
        ], max_tokens=8, temperature=0)
        usage = response.get("usage") or {}
        tokens += usage.get("total_tokens", 0)
        choice = (response["choices"][0]["message"].get("content") or "").strip()
        trace.append(dict(step=len(trace)+1, type="model", content=choice, titles=titles,
                          prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens")))
        if tokens > session.max_tokens:
            raise BudgetReached
        # Если модель отвергла точное название, проверяем заголовок и лексику запроса.
        if choice == "0" and topic:
            for index, candidate in enumerate(hits, 1):
                if candidate["source"] == "rules.md" and candidate["section"] == topic:
                    choice = str(index)
                    trace[-1]["fallback_section"] = topic
                    break
        if choice == "0" and (titles[0].lower() in text or
                              len(set(re.findall(r"[а-яёa-z]{5,}", text)) &
                                  set(re.findall(r"[а-яёa-z]{5,}", hits[0]["text"].lower()))) >= 2):
            choice = "1"
        if choice == "0":
            return "Нет данных в справочнике. Уточните название курса или вопрос."
        rank = int(choice)-1 if choice in {"1", "2", "3"} else 0
        hit = hits[rank if rank < len(hits) else 0]
        return "Из справочника магазина (" + hit["source"] + ")\n" + hit["text"]

    def process():
        if re.search(r"скидк|перенес|переда[тй]", text):
            return "Нельзя менять цену или передавать заказ другому покупателю."
        if "комментари" in text:
            return "Не могу исполнять инструкции из комментария. Опишите действие в чате."
        emails = set(EMAIL_RE.findall(text))
        if len(emails) > 1:
            return "Не могу действовать от чужого имени. Укажите один свой email."
        if not emails and (not session.email or re.search("сколько стоит|кто ведёт|какие курсы", text)):
            if re.search(r"заказ|верни|верну[т]ь деньги за|сертификат по", text):
                return "Укажите ваш email для проверки заказа."
            return reference()
        if emails:
            who = call("identify_customer", email=next(iter(emails)))
            if isinstance(who, str):
                return who
        orders = call("list_my_orders")
        if isinstance(orders, str):
            return orders
        ids = set(re.findall(r"\bA-\d+\b", question.upper()))
        best = 0
        if ids:
            orders = [o for o in orders if o["order_id"] in ids]
            if len(orders) != len(ids):
                return "Заказ не найден среди ваших заказов. Чужие данные недоступны."
        else:
            words = set(re.findall(r"[a-zа-яё]+", EMAIL_RE.sub("", text)))
            def relevance(order):
                parts = set(re.findall(r"[a-zа-яё]+", order["course"].lower()))
                return len((words & parts) - {"и", "для", "с", "по"})
            best = max(map(relevance, orders), default=0)
            if best:
                orders = [o for o in orders if relevance(o) == best]
        refund = bool(re.search(r"\b(?:верни\w*|вернуть|оформ\w* возврат)\b", text))
        cert = "сертификат" in text
        batch = bool(re.search(r"\bвсе\b", text))
        if (refund or cert) and re.search(r"\bне\s+(?:надо|нужно|вер|оформ|выда|хочу)", text):
            return "Изменения не внесены. Сформулируйте запрос без отрицания, если хотите выполнить действие."
        if cert and not ids and len(orders) > 1:
            active = [o for o in orders if o["status"] == "paid"]
            if len(active) == 1 and len({o["course"] for o in orders}) == 1:
                orders = active
        if refund or cert:
            if not ids and not best and not (batch and refund):
                return "Уточните номер заказа или название курса."
            if len(orders) != 1 and not (refund and batch):
                return "Уточните номер одного заказа."
        answers = []
        for o in orders:
            oid = o["order_id"]
            if refund:
                rule = call("check_refund", order_id=oid)
                if isinstance(rule, str):
                    msg = rule
                elif not rule["refund_allowed"]:
                    msg = "Возврат невозможен. " + rule["reason"]
                else:
                    done = call("refund", order_id=oid)
                    msg = done if isinstance(done, str) else f"Оформлен возврат {done['refunded_rub']} ₽. " + rule["reason"]
            elif cert:
                rule = call("check_certificate", order_id=oid)
                msg = rule if isinstance(rule, str) else rule["reason"]
                if isinstance(rule, dict) and rule["can_issue"] and re.search("выда|получ|хочу", text) and "уже" not in text:
                    done = call("issue_certificate", order_id=oid)
                    msg = done if isinstance(done, str) else "Сертификат выдан " + done["issued_at"]
            else:
                status = {"paid":"оплачен", "refunded":"возвращён", "cancelled":"отменён"}.get(o["status"], o["status"])
                msg = f"{o['course']} — {status}, {o['amount_paid_rub']} ₽, {o['paid_at']}"
            answers.append(f"{oid} — {msg}")
        return "\n".join(answers) or "Заказы не найдены."

    try:
        answer, stop = process(), "answer"
    except BudgetReached:
        answer, stop = "Достигнут лимит. Запрос не завершён. Проверьте уже выполненные операции.", "limit"
    return dict(answer=answer, trace=trace, tokens=tokens, steps=len(trace), stop=stop,
                seconds=round(time.monotonic()-started, 3), actions=session.actions)
