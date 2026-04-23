#!/bin/sh
uvicorn main:app \
  --host 0.0.0.0 \
  --port 8080 \
  --workers 4 \
  --loop uvloop \
  --timeout-keep-alive 60 \
  --timeout-graceful-shutdown 90 \
  --proxy-headers \
  --forwarded-allow-ips '*' \
  --access-log
