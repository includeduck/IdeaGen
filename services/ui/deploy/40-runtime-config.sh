#!/bin/sh
# API address is set at runtime (brief M1): write config.js from $API_BASE_URL at container start.
set -e
printf 'window.__CONFIG__ = {\n  apiBaseUrl: "%s",\n}\n' "${API_BASE_URL:-/api}" > /usr/share/nginx/html/config.js
