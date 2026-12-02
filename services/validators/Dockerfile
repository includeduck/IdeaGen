# syntax=docker/dockerfile:1
# Build from the repo root:  docker build -f services/validators/Dockerfile -t validators:<sha> .
FROM python:3.12.12-slim AS build
WORKDIR /build
COPY schemas/ ./schemas/
COPY services/validators/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --prefix=/install ./schemas -r requirements.txt

FROM python:3.12.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/validators/src/ ./src/

USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
