"""RAG без внешних зависимостей: BM25 по разделам rules.md и courses.md.

Документов мало и они короткие: каждый раздел «## ...» — один фрагмент,
заголовок документа прибавляется к нему, чтобы фрагмент был понятен без
соседей. Русские слова грубо стеммим обрезкой до 5 букв: «возврата»,
«возврат», «возвращаем» → «возвр».

Источники:
- AI_Agents_Seminar_2026-12-07.pdf, «BM25 и триграммы: два поиска в SQLite» и
  «Итог: выбирать поиск по задаче, а не по названию» — начинать с BM25,
  эмбеддинги добавлять, если видно, где простой поиск промахивается;
- там же, «Зачем резать документы на чанки»: естественная единица — слайд,
  у каждого кусочка сохраняем источник, заголовок и текст. У нас — раздел md;
- там же, «Вопрос: когда вообще имеет смысл делать RAG?»: поиск — инструмент
  агента, а не обязательный шаг перед ответом (search_docs в tools.py);
- там же про лемматизацию русского: «можно предварительно приводить слова к
  нормальной форме». Обрезка до 5 букв — своя упрощённая замена;
- формула BM25 (k1 = 1.2, b = 0.75): Robertson, Zaragoza. The Probabilistic
  Relevance Framework: BM25 and Beyond, 2009.
"""

import math
import re
from collections import Counter
from functools import lru_cache

from .policy import SHOP

# Своё: стоп-слова подобраны под вопросы покупателей, «курс» — потому что он есть в каждом разделе
STOP = {"и", "в", "во", "на", "по", "с", "со", "к", "о", "об", "у", "за", "из", "для", "не", "ли",
        "а", "но", "что", "как", "это", "мне", "мой", "моя", "мои", "я", "вы", "ваш", "есть",
        "какой", "какая", "какие", "сколько", "когда", "где", "кто", "нужно", "нужна", "курс", "курса",
        "курсе", "курсу"}


def tokens(text, stem=True):
    words = re.findall(r"[a-zа-яё0-9]+", text.lower().replace("ё", "е"))
    return [word[:5] if stem else word for word in words if word not in STOP]


@lru_cache(maxsize=2)
def chunks(stem=True):
    result = []
    for name in ("rules.md", "courses.md"):
        text = (SHOP / name).read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip()
        for section in re.split(r"\n(?=## )", text):
            heading = section.splitlines()[0].lstrip("# ").strip()
            result.append({"source": name, "section": heading, "text": section.strip(),
                           "tokens": tokens(f"{title} {heading} {heading} {section}", stem)})
    return result


def search(query, k=3, stem=True):
    docs = chunks(stem)
    query_tokens = tokens(query, stem)
    if not query_tokens:
        return []
    n = len(docs)
    avg = sum(len(d["tokens"]) for d in docs) / n
    df = Counter(t for d in docs for t in set(d["tokens"]))
    scored = []
    for doc in docs:
        tf = Counter(doc["tokens"])
        score = 0.0
        for term in query_tokens:
            if term not in tf:
                continue
            # BM25 (Robertson, Zaragoza 2009): idf · tf·(k1+1) / (tf + k1·(1 − b + b·len/avg)), k1=1.2, b=0.75
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * tf[term] * 2.2 / (tf[term] + 1.2 * (0.25 + 0.75 * len(doc["tokens"]) / avg))
        if score > 0:
            scored.append((score, doc))
    scored.sort(key=lambda item: -item[0])
    return [{"source": d["source"], "section": d["section"], "text": d["text"], "score": round(s, 2)}
            for s, d in scored[:k]]
