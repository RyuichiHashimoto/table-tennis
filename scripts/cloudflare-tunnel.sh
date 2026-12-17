#!/usr/bin/env bash
set -euo pipefail

exec cloudflared tunnel --url http://localhost:42000
