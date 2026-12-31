#!/bin/sh
set -eu

API_BASE_VALUE="${FRONTEND_API_BASE:-http://localhost:8000}"

cat > /app/public/env.js <<EOF
window.__env = window.__env || {
  API_BASE: '${API_BASE_VALUE}',
  GOOGLE_MAPS_KEY: '${GOOGLE_MAPS_BROWSER_KEY:-}'
};
EOF

# package-lock.json に記録した版だけを入れる
npm ci
npm start
