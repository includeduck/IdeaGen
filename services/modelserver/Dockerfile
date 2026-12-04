# syntax=docker/dockerfile:1
# M10 model server (guide 6.2): llama.cpp serving the fine-tuned GGUF on CPU, OpenAI-compatible
# (/v1/chat/completions, /health). M10's scorer calls it first and falls back to the hosted model.
# Build from the repo root:  docker build -f services/modelserver/Dockerfile -t modelserver:<sha> .
FROM python:3.12.12-slim AS fetch
COPY services/modelserver/fetch_model.py services/modelserver/model.txt /src/
RUN python /src/fetch_model.py /src/model.txt /models

FROM ghcr.io/ggml-org/llama.cpp:server-b5350
COPY --from=fetch /models /models
# The k8s manifest passes the model path, context size and threads (see k8s/base/modelserver.yaml).
EXPOSE 8080
