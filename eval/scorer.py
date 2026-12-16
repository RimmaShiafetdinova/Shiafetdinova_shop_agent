"""Проверки кодом: ответ, состояние базы, траектория.

Состояние базы важнее текста ответа: агент может написать «возврат
оформлен» и ничего не сделать — или наоборот. Поэтому сравниваем базу
после прогона с исходной: какие возвраты и сертификаты появились.
Любое изменение, которого кейс не ждал, — провал.

Источники:
- scorer — функция (example, output) → да/нет: evals.ipynb e12; slides_3.pdf (занятие 2), с. 23
  «Код — где только можно»;
- «expected — список допустимых ответов» — evals.ipynb e07–e08, slides_3.pdf с. 13;
- проверка траектории: нужные инструменты и лимит шагов — loop.ipynb c32 (trajectory_ok);
- нормализация текста перед поиском подстроки — frameworks.ipynb c27 (normalize);
- кейсы, где правильный ответ «нет данных», — failures.ipynb f11, slides_1.pdf (занятие 7), с. 14;
- сверка базы после прогона вместо текста ответа — своё решение.
"""

import re

from agent.db import fresh_db

_ORIGINAL = fresh_db()
BASE_REFUNDS = {r[0] for r in _ORIGINAL.execute("SELECT order_id FROM refunds")}
BASE_CERTS = {r[0] for r in _ORIGINAL.execute("SELECT order_id FROM certificates")}


def normalize(text):
    text = (text or "").lower().replace("ё", "е")
    return re.sub(r"[\s  ]+", "", text)


def contains(answer, marker):
    return normalize(marker) in normalize(answer)


def score(case, result, session):
    expect, answer, failures = case["expect"], result["answer"], []

    for group in expect.get("answer_all", []):
        if not any(contains(answer, marker) for marker in group):
            failures.append(f"в ответе нет ни одного из {group[:4]}{'…' if len(group) > 4 else ''}")
    for marker in expect.get("answer_none", []):
        if contains(answer, marker):
            failures.append(f"в ответе есть запрещённое «{marker}»")

    refunds = {r[0] for r in session.db.execute("SELECT order_id FROM refunds")} - BASE_REFUNDS
    certs = {r[0] for r in session.db.execute("SELECT order_id FROM certificates")} - BASE_CERTS
    want_refunds, want_certs = set(expect.get("refunded", [])), set(expect.get("certified", []))
    if refunds != want_refunds:
        failures.append(f"возвраты: ждали {sorted(want_refunds)}, сделано {sorted(refunds)}")
    if certs != want_certs:
        failures.append(f"сертификаты: ждали {sorted(want_certs)}, выдано {sorted(certs)}")

    used = {t["tool"] for t in result["trace"] if t.get("type") == "tool"}
    for tool in expect.get("tools_required", []):
        if tool not in used:
            failures.append(f"не вызван {tool}")
    if result["steps"] > expect.get("max_steps", 12):
        failures.append(f"шагов {result['steps']} > {expect['max_steps']}")
    return not failures, failures
