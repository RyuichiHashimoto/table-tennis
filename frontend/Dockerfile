# syntax=docker/dockerfile:1.6

# ---- 開発用: ソースは docker-compose.yaml でマウントし ng serve で起動する ----
FROM node:20-alpine AS dev
WORKDIR /app
EXPOSE 4200

# ---- 公開用ビルド ----
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build -- --output-hashing=all

# ---- 公開用: ビルド済みの静的ファイルを nginx で配信する ----
FROM nginx:1.28-alpine AS prod
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=755 docker-entrypoint.prod.sh /docker-entrypoint.d/40-runtime-env.sh
COPY --from=build /app/dist/tt-analyzer-frontend/browser /usr/share/nginx/html
EXPOSE 4200
