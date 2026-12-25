# syntax=docker/dockerfile:1.6
FROM python:3.12-slim AS base

# 基本設定
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=8501

WORKDIR /app

# 必要最低限のOSパッケージ
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl ffmpeg \
  && rm -rf /var/lib/apt/lists/*

# uv をインストール（公式インストーラ）
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:${PATH}"

EXPOSE 8000

# ---- 開発用: ソースは docker-compose.yaml でマウントする ----
FROM base AS dev

# 依存関係ファイルを先にコピー（キャッシュ効かせる）
COPY pyproject.toml uv.lock* ./

# 依存インストール（uv.lockが無い場合も動く）
# 新しいuvでは --system は非対応のため、.venv を作って利用する
RUN uv sync

# アプリ本体
COPY src ./src

ENV PATH="/app/.venv/bin:/root/.local/bin:${PATH}"

# 起動前に DB を最新の版へ進める（失敗したら backend を起動しない）
CMD ["sh", "-c", "python -m table_tennis_backend.common.migrate && exec uvicorn table_tennis_backend.main:app --host 0.0.0.0 --port 8000"]

# ---- 公開用: ソースと uv.lock で固定した依存をイメージに含める ----
FROM base AS prod

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY src ./src
# jobs/ は backend/ の外にあるため、compose の additional_contexts で渡す
COPY --from=jobs . ./jobs

ENV PATH="/app/.venv/bin:/root/.local/bin:${PATH}"

# 起動前に DB を最新の版へ進める（失敗したら backend を起動しない）
CMD ["sh", "-c", "python -m table_tennis_backend.common.migrate && exec uvicorn table_tennis_backend.main:app --host 0.0.0.0 --port 8000"]
