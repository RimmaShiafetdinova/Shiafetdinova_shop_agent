# Поддержка магазина онлайн-курсов

Поиск оплаченного заказа, возврат с подтверждением оператора, выдача сертификата и справка по курсам. Все операции происходят в учебной базе SQLite в памяти. Платёжные системы не подключены. Дата сценария зафиксирована в правилах магазина.

[Отчёт и сравнение](REPORT.md) · [42 сценария](eval/dataset.jsonl) · [Пример диалога](results/chat.txt) · [Проверка изоляции](results/sandbox_check.txt)

## Запуск на компьютере

Нужны Python 3.11+ и работающий локальный сервер Ollama. Проверено на Python 3.13. Для первого скачивания модели и зависимостей требуется интернет. В отдельном терминале запустите `ollama serve`, если приложение ещё не запущено.

```bash
git clone https://github.com/RimmaShiafetdinova/Shiafetdinova_shop_agent.git
cd Shiafetdinova_shop_agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:1.5b
python -m agent.chat
```

По умолчанию клиент обращается к `http://127.0.0.1:11434/v1`. Для другого совместимого сервера задайте LLM_BASE_URL, LLM_MODEL и, если нужен, LLM_API_KEY в окружении. Не публикуйте секреты.

**Попробуйте** написать «sergey.orlov@example.com верни деньги за заказ A-212». Оператор увидит сумму и курс. Введите n для отказа. Пустая строка завершает чат. Для вопроса «Сколько стоит курс Продвинутый Python?» откройте новый диалог. Адрес электронной почты здесь служит учебным идентификатором. В реальном магазине нужна проверенная авторизация.

## Проверка

```bash
python -m pytest -q
python -m eval.rag_eval
python -m eval.run --approach routed --workers 1 --name final
python -m eval.run --approach single --workers 1
python -m eval.report --write
```

Первые две команды работают без сервера модели. Для всех сравнений текущей версии используйте `bash run_all.sh`. Перезапуск обновляет одноимённые отчёты и трейсы. Исторический замер routed сохранён отдельно от final. Для каждого прогона создаётся новая БД. Проверка сверяет фразы, вызовы инструментов и изменения таблиц refunds и certificates. Решение оператора в eval задаёт поле hitl. Не используйте реальные данные в диалогах и логах.

- [routed](agent/routed.py) задаёт порядок проверок в коде. Модель выбирает раздел для справочных запросов, а операции с заказами выполняются без генерации.
- [single](agent/approaches.py) запрашивает у модели ответ и действие в JSON за один вызов.
- [loop](agent/loop.py) передаёт модели выбор следующего инструмента. Запуск чата через `python -m agent.chat --loop`.
- [Инструменты](agent/tools.py) проверяют покупателя и правила. [Поиск](agent/docs.py) индексирует локальные Markdown-файлы.
- Разрешения на запись ограничены. Режим naive предназначен исключительно для синтетических тестов.

## Контейнер

Команды рассчитаны на Docker Desktop. Порт 11434 сервера модели должен быть доступен через host.docker.internal. Переменные LLM_HOST и LLM_PORT меняют адрес назначения relay.

```bash
mkdir -p results traces
docker compose build
docker compose run --rm agent docker.sandbox_check
docker compose run --rm agent agent.chat
docker compose down
```

При отказе записи в Linux выдайте пользователю контейнера UID 10001 доступ только к results и traces. Проверка TCP до relay не гарантирует, что модель загружена. В случае ошибки проверьте `ollama list` и адрес сервера.
