"""Прогон eval: python -m eval.run --approach loop --runs 3

Каждый кейс × runs прогонов, у каждого прогона — своя копия базы.
Результаты — в results/<name>.json, полный трейс каждого прогона —
в traces/<name>/<кейс>-<n>.json (шаги, вызовы инструментов, токены).

Источники:
- run: каждый пример несколько раз, запросы параллельно — evals.ipynb e14, loop.ipynb c32;
- dataset в JSONL — evals.ipynb e08, slides_3.pdf (занятие 2), с. 21;
- baseline сохраняем в файл и сравниваем следующие прогоны — evals.ipynb e16;
- «от 20 кейсов, каждый по 3 раза; доля успешных, токены, время» — project_1.pdf;
- трейсы «лог каждого прогона: шаги, вызовы инструментов, токены» — project_1.pdf,
  фича «Трейсы»; сохранение трейса для просмотра без модели — detective.ipynb d22.
"""

import argparse
import json
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent import llm
from agent.approaches import APPROACHES
from agent.tools import Session

from .scorer import score

ROOT = Path(__file__).resolve().parent.parent


def load_cases(path=ROOT / "eval" / "dataset.jsonl", tags=None, ids=None):
    cases = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    if tags:
        cases = [c for c in cases if set(tags) & set(c["tags"])]
    if ids:
        cases = [c for c in cases if c["id"] in ids]
    return cases


def run_one(case, approach, n, chat=None):
    decision = case.get("hitl", "approve") == "approve"
    asked = []

    def confirm(action):  # в eval оператор — правило кейса (hitl); своё решение для автоматической проверки HITL
        asked.append(action)
        return decision

    session = Session(confirm=confirm, faults=set(filter(None, [case.get("fault")])), **case.get("budget", {}))
    started = time.time()
    try:
        result = APPROACHES[approach](case["input"], session, chat=chat)
        ok, failures = score(case, result, session)
    except Exception as error:  # API упал — прогон провален, но eval идёт дальше (своё)
        result = {"answer": "", "trace": [], "steps": 0, "tokens": 0, "stop": "exception",
                  "seconds": round(time.time() - started, 2), "actions": session.actions,
                  "exception": f"{type(error).__name__}: {error}", "traceback": traceback.format_exc()}
        ok, failures = False, [f"исключение: {type(error).__name__}: {error}"]
    result.pop("messages", None)
    return {"id": case["id"], "tags": case["tags"], "run": n, "approach": approach, "ok": ok,
            "failures": failures, "hitl_asked": asked, **result}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--approach", choices=list(APPROACHES), default="loop")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--tags", nargs="*")
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--name", help="имя прогона; по умолчанию — подход")
    args = parser.parse_args(argv)
    name = args.name or args.approach
    cases = load_cases(tags=args.tags, ids=args.ids)
    jobs = [(case, n) for case in cases for n in range(1, args.runs + 1)]
    print(f"{name}: {len(cases)} кейсов × {args.runs} = {len(jobs)} прогонов, модель {llm.MODEL}, "
          f"рассуждения {'вкл' if llm.THINKING else 'выкл'}")

    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        records = list(pool.map(lambda job: run_one(job[0], args.approach, job[1]), jobs))

    trace_dir = ROOT / "traces" / name
    trace_dir.mkdir(parents=True, exist_ok=True)
    for record in records:
        (trace_dir / f"{record['id']}-{record['run']}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    meta = {"name": name, "approach": args.approach, "model": llm.MODEL, "thinking": llm.THINKING,
            "runs": args.runs, "cases": len(cases), "wall_seconds": round(time.time() - started, 1),
            "date": time.strftime("%Y-%m-%d %H:%M")}
    out = ROOT / "results" / f"{name}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"meta": meta, "records": [{k: v for k, v in r.items() if k != "traceback"}
                                                          for r in records]},
                              ensure_ascii=False, indent=1), encoding="utf-8")

    n = len(records)
    print(f"ok {sum(r['ok'] for r in records)}/{n} ({sum(r['ok'] for r in records) / n:.0%}), "
          f"токенов {sum(r['tokens'] for r in records) / n:.0f}, {sum(r['seconds'] for r in records) / n:.1f} с "
          f"на прогон → {out.relative_to(ROOT)}")
    for record in records:
        if not record["ok"]:
            print(f"  ✗ {record['id']:24} #{record['run']} {'; '.join(record['failures'])[:150]}")


if __name__ == "__main__":
    main()
