"""Клиент OpenAI-совместимого API на стандартной библиотеке.

Источник: recap.ipynb, ячейка c01 (функция chat); то же в evals.ipynb e01 и
loop.ipynb c01 — голый HTTP через urllib, переменные LLM_BASE_URL,
LLM_API_KEY, LLM_MODEL. Слайд «Прямой вызов», slides_4.pdf (занятие 1), с. 33:
«SDK — обёртка над одним POST /chat/completions; в демо — голый HTTP».
"""

import json
import os
import time
import urllib.error
import urllib.request

# Адрес и модель по умолчанию — как в frameworks.ipynb c03 и failures.ipynb f02
BASE_URL = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
API_KEY = os.environ.get("LLM_API_KEY", "EMPTY")
MODEL = os.environ.get("LLM_MODEL", "qwen2.5:1.5b")
# Источник: failures.ipynb f00/f02 (FAST): «Рассуждения выключены: с ними модель решает многое,
# но в разы дольше»; сравнение вкл/выкл — evals.ipynb e21, slides_3.pdf (занятие 2) с. 25
THINKING = os.environ.get("LLM_THINKING", "0") == "1"
# Источник: AI_Agents_Lecture_2026-11-09.pdf (занятие 3), «Когда остановиться: ответ, лимиты,
# бюджет и время»: тайм-ауты нужны и на всю задачу, и на отдельный вызов
TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "120"))


def chat(messages, tools=None, retries=2, **params):
    params.setdefault("max_tokens", 160)
    body = {"model": MODEL, "messages": messages, **params}
    if tools:
        body["tools"] = tools
    if not THINKING:  # источник: recap.ipynb c01 — chat(..., reasoning=False)
        body["chat_template_kwargs"] = {"enable_thinking": False}
    request = urllib.request.Request(
        f"{BASE_URL}/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"})
    # Своё: повтор при сетевой ошибке — на занятиях не было; нужен, чтобы eval из 126 прогонов
    # не терял прогоны из-за разового обрыва соединения
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == retries:
                raise RuntimeError(f"LLM API недоступен ({BASE_URL}): {error}") from error
            time.sleep(2 * (attempt + 1))
