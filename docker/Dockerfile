# Источник: slides.pdf (занятие 8), с. 27 — не root, запись только в рабочую папку;
# AI_Agents_Seminar_2026-11-30.pdf, «Лимиты и Docker: что именно ограничиваем»
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin agent

WORKDIR /app
COPY agent ./agent
COPY eval ./eval
COPY shop ./shop
COPY tests ./tests
COPY docker/__init__.py docker/sandbox_check.py ./docker/
COPY pytest.ini ./
# код и данные принадлежат root и только читаются; писать агент может лишь в results/ и traces/
RUN chmod -R a-w /app && mkdir -p /app/results /app/traces && chown agent /app/results /app/traces

USER agent
ENTRYPOINT ["python", "-m"]
CMD ["eval.run", "--approach", "loop"]
