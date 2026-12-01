# syntax=docker/dockerfile:1
# Scouts run as a CronJob/Job, not a server:  python -m scouts --source all --out /data/cards.jsonl
FROM python:3.12.12-slim AS build
WORKDIR /build
COPY schemas/ ./schemas/
COPY services/scouts/ ./scouts/
RUN pip install --no-cache-dir --prefix=/install ./schemas ./scouts

FROM python:3.12.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
COPY --from=build /install /usr/local
USER 10001
WORKDIR /data
ENTRYPOINT ["python", "-m", "scouts"]
CMD ["--source", "all", "--limit", "500"]
