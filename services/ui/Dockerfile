# syntax=docker/dockerfile:1
# Build from the repo root:  docker build -f services/ui/Dockerfile -t ui:<sha> .
FROM node:24.11-alpine AS build
WORKDIR /ui
COPY services/ui/package.json services/ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY services/ui/ ./
# src imports ../../../../schemas/examples/*.json (repo-relative); from /ui that resolves to /schemas
COPY schemas/examples/ /schemas/examples/
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY services/ui/deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY services/ui/deploy/40-runtime-config.sh /docker-entrypoint.d/40-runtime-config.sh
COPY --from=build /ui/dist /usr/share/nginx/html
USER root
RUN chown 101:101 /usr/share/nginx/html/config.js && chmod 0755 /docker-entrypoint.d/40-runtime-config.sh
USER 101
EXPOSE 8080
