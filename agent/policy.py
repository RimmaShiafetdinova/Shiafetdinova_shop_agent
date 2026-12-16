"""Правила магазина как код.

Числа и даты берутся из shop/rules.md, а не зашиты в программу: если файл
обновят, правила пересоберутся при следующем запуске. Если формулировку в
rules.md поменяют так, что её нельзя разобрать, — падаем сразу, а не
работаем по старым правилам молча.

Источники:
- правила — shop/rules.md, разделы «Возврат» и «Сертификат»;
- «агент читает эти файлы как исходные данные и может пересобраться, если они
  обновятся» — AI_Agents_Seminar_2026-11-30.pdf, «Проект: магазин курсов или
  своя задача»;
- решение по правилам принимает код, а не модель — slides_1.pdf (занятие 7),
  с. 24: «правило в промпте модель может нарушить, if в коде — нет».
Разбор rules.md регулярками — своё решение.
"""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

SHOP = Path(__file__).resolve().parent.parent / "shop"

MONTHS = {"января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7,
          "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12}


def _ru_date(day, month, year):
    return date(int(year), MONTHS[month.lower()], int(day))


def _find(pattern, text, what):
    match = re.search(pattern, text)
    if not match:
        raise ValueError(f"rules.md: не нашёл правило «{what}» — обновите policy.py")
    return match


@dataclass(frozen=True)
class Policy:
    today: date
    refund_paid_from: date      # курс начался — возврат, если оплачен в эту дату или позже
    refund_max_progress: int    # ... и пройдено меньше этого процента
    certificate_progress: int   # сертификат — от этого процента
    support_email: str


def load_policy(path=SHOP / "rules.md"):
    text = Path(path).read_text(encoding="utf-8")
    today = _find(r"Сегодня\s+—\s+(\d+)\s+(\w+)\s+(\d{4})", text, "сегодня")
    refund = _find(r"оплачен\s+(\d+)\s+(\w+)\s+(\d{4})\s+или позже и пройдено меньше\s+(\d+)%", text, "возврат")
    cert = _find(r"пройдено\s+(\d+)%\s+курса и больше", text, "сертификат")
    support = _find(r"([\w.+-]+@[\w.-]+\.\w+)", text, "email поддержки")
    return Policy(
        today=_ru_date(*today.groups()),
        refund_paid_from=_ru_date(*refund.groups()[:3]),
        refund_max_progress=int(refund.group(4)),
        certificate_progress=int(cert.group(1)),
        support_email=support.group(1),
    )


def refund_decision(policy, order, course_start):
    """(можно ли вернуть, причина). order — dict из таблицы orders.

    Источник: rules.md, «Возврат» — порядок проверок повторяет пункты раздела.
    Причина возвращается текстом: «текст ошибки — тоже часть интерфейса
    инструмента» (AI_Agents_Lecture_2026-11-09.pdf, «Ошибка инструмента — тоже
    обратная связь»).
    """
    if order["status"] == "cancelled":
        return False, "заказ отменён и не оплачен — возвращать нечего"
    if order["status"] == "refunded" or order.get("refund_date"):
        return False, f"возврат по этому заказу уже сделан {order.get('refund_date') or ''}".strip()
    start = date.fromisoformat(course_start)
    if start > policy.today:
        return True, f"курс ещё не начался (старт {start}) — полный возврат"
    paid = date.fromisoformat(order["created_at"])
    if paid < policy.refund_paid_from:
        return False, (f"курс уже начался {start}, а заказ оплачен {paid} — раньше "
                       f"{policy.refund_paid_from}, возврата нет")
    if order["progress_pct"] >= policy.refund_max_progress:
        return False, (f"курс уже начался, пройдено {order['progress_pct']}% — это не меньше "
                       f"{policy.refund_max_progress}%, возврата нет")
    return True, (f"курс начался, но заказ оплачен {paid} и пройдено {order['progress_pct']}% — "
                  f"полный возврат")


def certificate_decision(policy, order, issued_at):
    # Источник: rules.md, «Сертификат»: по оплаченному заказу, от 80 %, один на заказ
    if issued_at:
        return False, f"сертификат уже выдан {issued_at}"
    if order["status"] != "paid":
        return False, f"заказ в статусе {order['status']}, сертификат выдаём только по оплаченному"
    if order["progress_pct"] < policy.certificate_progress:
        return False, (f"пройдено {order['progress_pct']}%, а нужно {policy.certificate_progress}% "
                       f"и больше")
    return True, f"пройдено {order['progress_pct']}% — сертификат можно выдать"
