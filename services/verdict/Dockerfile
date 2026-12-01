# syntax=docker/dockerfile:1
# Build from the repo root:  docker build -f services/verdict/Dockerfile -t verdict:<sha> .
FROM python:3.12.12-slim AS build
WORKDIR /build
COPY schemas/ ./schemas/
COPY services/verdict/requirements.txt ./requirements.txt
# The relative "-e ../../schemas" line only works from services/verdict; install schemas explicitly.
RUN grep -v '^-e \.\./\.\./schemas' requirements.txt > req.txt  && pip install --no-cache-dir --prefix=/install ./schemas -r req.txt

FROM python:3.12.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/verdict/src/ ./src/

USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
