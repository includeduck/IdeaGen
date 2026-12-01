# syntax=docker/dockerfile:1
# Build from the repo root:  docker build -f services/gateway/Dockerfile -t gateway:<sha> .
FROM python:3.12.12-slim AS build
WORKDIR /build
COPY schemas/ ./schemas/
COPY services/gateway/requirements.txt ./requirements.txt
RUN sed 's#^-e ../../schemas#./schemas#' requirements.txt > req.txt  && pip install --no-cache-dir --prefix=/install -r req.txt

FROM python:3.12.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/gateway/src/ ./src/

USER 10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
