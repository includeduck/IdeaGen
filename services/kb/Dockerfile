# syntax=docker/dockerfile:1
# Build from the repo root:  docker build -f services/kb/Dockerfile -t kb:<sha> .
FROM python:3.12.12-slim AS build
WORKDIR /build
COPY schemas/ ./schemas/
COPY services/kb/requirements.txt ./requirements.txt
# The relative "-e ../../schemas" line only works from services/kb; install schemas explicitly.
RUN grep -v '^-e \.\./\.\./schemas' requirements.txt > req.txt  && pip install --no-cache-dir --prefix=/install ./schemas -r req.txt
# Bake the ONNX models into the image: under the NetworkPolicy only M5 may reach the internet.
ENV FASTEMBED_CACHE_PATH=/models HF_HUB_DISABLE_SYMLINKS_WARNING=1
COPY services/kb/src/ml.py /tmp/ml.py
RUN PYTHONPATH=/install/lib/python3.12/site-packages python -c "import sys; sys.path.insert(0, \"/tmp\"); import ml; ml.embedder(); ml.reranker()"
FROM python:3.12.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/kb/src/ ./src/
ENV FASTEMBED_CACHE_PATH=/models HF_HUB_OFFLINE=1
COPY --from=build /models /models
COPY services/kb/alembic.ini ./alembic.ini
COPY services/kb/migrations/ ./migrations/
USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
