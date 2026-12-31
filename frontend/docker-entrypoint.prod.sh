#!/bin/sh
# コンテナ起動時に API の URL と公開用の印を env.js へ書き込む（nginx イメージが起動前に実行する）
set -eu

: "${FRONTEND_API_BASE:?FRONTEND_API_BASE is required}"

cat > /usr/share/nginx/html/env.js <<EOF
window.__env = window.__env || {
  API_BASE: '${FRONTEND_API_BASE}',
  GOOGLE_MAPS_KEY: '${GOOGLE_MAPS_BROWSER_KEY:-}',
  IS_PUBLIC: true
};
EOF
