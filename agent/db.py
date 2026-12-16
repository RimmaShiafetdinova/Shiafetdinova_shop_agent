"""База магазина: каждый запуск агента получает свою копию в памяти.

Прогоны eval идут параллельно и делают возвраты — общая база перемешала бы
результаты. Исходный shop.sql при этом не меняется никогда.

Источник: shop.sql, строка 2 — загрузка через sqlite3 executescript.
Идея «опыты идут параллельно, данные не меняем» — failures.ipynb f10
(refund возвращает "ok", не трогая ORDERS); копия в памяти вместо этого — своё.
"""

import sqlite3
from functools import lru_cache
from pathlib import Path

from .policy import SHOP


@lru_cache(maxsize=1)
def _script(path=str(SHOP / "shop.sql")):
    return Path(path).read_text(encoding="utf-8")


def fresh_db():
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.executescript(_script())
    return connection
