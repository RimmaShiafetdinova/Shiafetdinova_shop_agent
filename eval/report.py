"""Сводная таблица по прогонам: python -m eval.report [--write]

Читает все results/*.json. --write вставляет таблицы в REPORT.md между
метками <!-- results:start --> и <!-- results:end -->.

Источники:
- report: accuracy, токены, секунды на ответ — evals.ipynb e14; «качество · стоимость ·
  время» — slides_3.pdf (занятие 2), с. 25;
- «что с чем путает», провалы глазами — evals.ipynb e18–e19, slides_3.pdf с. 24;
- карта по типам задач (теги) — AI_Agents_Seminar_2026-12-07.pdf, «Вопрос: не подгоняем
  ли мы агента под собственный eval?»;
- сводная таблица проекта — project_1.pdf («REPORT.md: таблица результатов»);
  итоговая таблица по опытам — failures.ipynb f21 (CATALOG).
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["naive", "weakprompt", "single", "loop", "pydantic"]


def load():
    runs = {}
    for path in sorted((ROOT / "results").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        runs[data["meta"]["name"]] = data
    return dict(sorted(runs.items(), key=lambda kv: (ORDER.index(kv[0]) if kv[0] in ORDER else 99, kv[0])))


def wilson(successes, n, z=1.96):
    """95%-й интервал Уилсона для доли.

    Источник: AI_Agents_Seminar_2026-12-07.pdf, «Что можно узнать из пятнадцати ответов»
    (12 из 15 → 55–93 %); формула — Wilson E. B. Probable Inference, the Law of Succession,
    and Statistical Inference. JASA, 1927.
    """
    if not n:
        return 0.0, 0.0
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def pct(values):
    values = list(values)
    return f"{sum(values) / len(values):.0%}" if values else "—"


def summary(runs):
    lines = ["| Прогон | Модель | Кейсов × прогонов | Успешных прогонов | 95% ДИ кейсов | Кейс прошёл во всех прогонах | "
             "Токенов на прогон | Секунд на прогон | Шагов | Упёрся в лимит |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for name, data in runs.items():
        records, meta = data["records"], data["meta"]
        by_case = defaultdict(list)
        for r in records:
            by_case[r["id"]].append(r["ok"])
        n = len(records)
        thinking = " +think" if meta["thinking"] else ""
        # прогоны одного кейса не независимы, поэтому интервал считаем по кейсам (доля «прошёл во всех»)
        low, high = wilson(sum(all(v) for v in by_case.values()), len(by_case))
        lines.append(f"| {name} | {meta['model']}{thinking} | {meta['cases']} × {meta['runs']} | {pct(r['ok'] for r in records)} | "
                     f"{low:.0%}–{high:.0%} | "
                     f"{pct(all(v) for v in by_case.values())} | {sum(r['tokens'] for r in records) / n:.0f} | "
                     f"{sum(r['seconds'] for r in records) / n:.1f} | {sum(r['steps'] for r in records) / n:.1f} | "
                     f"{sum(r['stop'] not in ('answer',) for r in records)} |")
    return "\n".join(lines)


def by_tag(runs):
    tags = sorted({t for d in runs.values() for r in d["records"] for t in r["tags"]})
    lines = ["| Тег | " + " | ".join(runs) + " |", "|---|" + "---|" * len(runs)]
    for tag in tags:
        cells = [pct(r["ok"] for r in d["records"] if tag in r["tags"]) for d in runs.values()]
        lines.append(f"| {tag} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def failures(runs, limit=12):
    out = []
    for name, data in runs.items():
        bad = Counter((r["id"], f) for r in data["records"] for f in r["failures"])
        if not bad:
            continue
        out.append(f"\n**{name}**\n")
        for (case, failure), count in bad.most_common(limit):
            out.append(f"- `{case}` ×{count}: {failure}")
    return "\n".join(out) or "Ошибок нет."


def render(runs):
    return (f"### Сводка\n\n{summary(runs)}\n\n### По тегам\n\n{by_tag(runs)}\n\n"
            f"### Частые провалы\n{failures(runs)}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="обновить таблицы в REPORT.md")
    args = parser.parse_args()
    runs = load()
    if not runs:
        print("results/ пуст — сначала python -m eval.run")
        return
    text = render(runs)
    print(text)
    if args.write:
        report = ROOT / "REPORT.md"
        body = report.read_text(encoding="utf-8")
        body = re.sub(r"<!-- results:start -->.*<!-- results:end -->",
                      lambda _: f"<!-- results:start -->\n{text}\n<!-- results:end -->", body, flags=re.S)
        report.write_text(body, encoding="utf-8")
        print("REPORT.md обновлён")


if __name__ == "__main__":
    main()
