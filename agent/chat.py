"""Чат с агентом в терминале: python -m agent.chat

Возврат денег спрашивает подтверждение у вас — вы здесь оператор.
Каждый ход пишется в traces/chat-<время>.jsonl.

Источники:
- confirm через input() — loop.ipynb c29;
- история диалога хранится в harness и передаётся целиком — recap.ipynb c03–c05,
  slides_4.pdf (занятие 1), с. 32 «Я — harness»;
- вывод вызовов по ходу работы — frameworks.ipynb c06b, detective.ipynb d10;
- консольный чат с контекстом и подтверждением засчитывается как интерфейс —
  AI_Agents_Lecture_2026-12-10.pdf, «Консоль, skills и лимиты: что засчитают».
"""

import json
import sys
import time
from pathlib import Path

from .loop import run_agent
from .routed import routed
from .tools import Session

GREY, YELLOW, RESET = "\033[90m", "\033[33m", "\033[0m"  # цвета как в frameworks.ipynb c06b


def confirm(action):
    print(f"\n{YELLOW}⚠ Агент хочет вернуть {action['amount_rub']} ₽ за заказ {action['order_id']} "
          f"({action['course']}) покупателю {action['email']}.{RESET}")
    return input("Подтвердить? [y/N] ").strip().lower() in ("y", "yes", "д", "да")


def show(event):
    if event["type"] == "tool":
        mark = "✗" if event["error"] else "→"
        print(f"{GREY}  {mark} {event['tool']}({json.dumps(event['args'], ensure_ascii=False)}) "
              f"{event['result'][:120]}{RESET}")


def main():
    session = Session(confirm=confirm)
    history = None
    log = Path("traces") / f"chat-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    log.parent.mkdir(exist_ok=True)
    print("Поддержка магазина курсов. Пустая строка — выход.")
    while True:
        try:
            question = input("\nВы: ").strip()
        except EOFError:
            break
        if not question:
            break
        if "--loop" in sys.argv:
            result = run_agent(question, session, history=history, on_event=show)
            history = result["messages"]
        else:
            result = routed(question, session)
            for event in result["trace"]:
                show(event)
        print(f"\nАгент: {result['answer']}")
        print(f"{GREY}  шагов {result['steps']}, токенов {result['tokens']}, {result['seconds']} с{RESET}")
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({k: v for k, v in result.items() if k != "messages"}, ensure_ascii=False) + "\n")
    print(f"Трейс: {log}")


if __name__ == "__main__":
    sys.exit(main())
