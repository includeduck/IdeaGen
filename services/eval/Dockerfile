# syntax=docker/dockerfile:1
# M13 nightly evaluation harness, run as the `eval` Job (k8s/eval-job.yaml), not a Deployment.
# Build from the repo root:  docker build -f services/eval/Dockerfile -t eval:<sha> .
FROM python:3.12.12-slim AS build
WORKDIR /build
COPY schemas/ ./schemas/
COPY services/eval/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --prefix=/install ./schemas -r requirements.txt

FROM python:3.12.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 EVAL_DATA_DIR=/app/data
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/eval/src/ ./src/
COPY eval/retrieval/queries.yaml eval/retrieval/baseline.json ./data/retrieval/
COPY eval/verdict/labelled_set.yaml eval/verdict/requests.jsonl ./data/verdict/

USER 10001
CMD ["python", "-m", "src.harness"]
