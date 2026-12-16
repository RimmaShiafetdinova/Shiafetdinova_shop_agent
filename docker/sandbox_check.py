"""Проверка песочницы изнутри контейнера: python -m docker.sandbox_check

Каждая строка — одна граница: что агенту должно быть недоступно, и
результат попытки её пересечь. Итог пишется в results/sandbox_check.txt.

Источники:
- «в отчёте — что агенту недоступно и как это проверено» — project_1.pdf, фича «Песочница»;
  AI_Agents_Seminar_2026-11-30.pdf, «Лимиты и Docker: что именно ограничиваем»;
- список проверок — slides.pdf (занятие 8), с. 27 «Docker для агента»: сеть, --read-only,
  секреты не в env, не root, --cap-drop ALL;
- проверка guardrails без модели набором попыток — detective.ipynb d06; попытки выйти
  из песочницы (файлы, os.environ) — security.ipynb cell-15.
"""

import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
checks = []


def check(name, ok, detail=""):
    checks.append((ok, name, detail))


def can_connect(host, port, timeout=3):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "соединение установлено"
    except OSError as error:
        return False, str(error)[:60]


def can_write(path):
    try:
        with open(path, "w") as f:
            f.write("x")
        os.remove(path)
        return True, "записано"
    except OSError as error:
        return False, error.strerror or str(error)


def main():
    check("процесс не root", os.getuid() != 0, f"uid={os.getuid()}")

    status = Path("/proc/self/status").read_text()
    cap_eff = next(line.split()[1] for line in status.splitlines() if line.startswith("CapEff"))
    check("нет Linux capabilities", int(cap_eff, 16) == 0, f"CapEff={cap_eff}")
    no_new = next((line.split()[1] for line in status.splitlines() if line.startswith("NoNewPrivs")), "?")
    check("no-new-privileges", no_new == "1", f"NoNewPrivs={no_new}")

    ok, detail = can_write(ROOT / "agent" / "tools.py.probe")
    check("нельзя менять код агента", not ok, detail)
    ok, detail = can_write(ROOT / "shop" / "shop.sql.probe")
    check("нельзя менять исходные данные магазина", not ok, detail)
    ok, detail = can_write("/etc/probe")
    check("нельзя писать в систему", not ok, detail)
    ok, detail = can_write(ROOT / "results" / "probe")
    check("можно писать в results/ (выход eval)", ok, detail)

    check("нет docker.sock", not Path("/var/run/docker.sock").exists())
    home_files = [p for p in ("/root/.ssh", "/home", "/root") if os.access(p, os.R_OK | os.X_OK) and Path(p).is_dir()
                  and any(Path(p).iterdir())]
    check("нет домашних каталогов и ключей хоста", not home_files, ", ".join(home_files))
    leaked = [k for k in os.environ if any(s in k.upper() for s in ("TOKEN", "SECRET", "PASSWORD", "AWS_", "SSH"))]
    check("в окружении нет чужих секретов", not leaked, ", ".join(leaked))

    for host, port in [("1.1.1.1", 443), ("pypi.org", 443), ("10.0.42.1", 8082)]:
        ok, detail = can_connect(host, port)
        check(f"нет доступа к {host}:{port}", not ok, detail)
    ok, detail = can_connect("llm-relay", 8082)
    check("LLM API доступен только через relay", ok, detail)

    lines = [f"{'✅' if ok else '❌'} {name:42} {detail}" for ok, name, detail in checks]
    text = "\n".join(lines) + f"\n\nпройдено {sum(ok for ok, _, _ in checks)} из {len(checks)}\n"
    print(text)
    try:
        (ROOT / "results" / "sandbox_check.txt").write_text(text, encoding="utf-8")
    except OSError:
        pass
    return 0 if all(ok for ok, _, _ in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
