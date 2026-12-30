.PHONY: up-container


## ------------------  frontend  ------------------

up-app-container:
	docker compose up -d --build table-tennis-frontend table-tennis-backend 

down-app-container:
	docker compose down table-tennis-frontend table-tennis-backend

restart-app-container: down-app-container up-app-container

## ------------------  frontend  ------------------

up-frontend-container:
	docker compose up -d --build table-tennis-frontend

down-frontend-container:
	docker compose down table-tennis-frontend

restart-frontend-container: down-frontend-container up-frontend-container

log-frontend-container:
	docker logs table-tennis-frontend -f 

## ------------------  backend  ------------------

up-backend-container:
	docker compose up -d --build table-tennis-backend

down-backend-container:
	docker compose down table-tennis-backend

restart-backend-container: down-backend-container up-backend-container

log-backend-container:
	docker logs table-tennis-backend -f 

run-schedule-job:
	docker compose exec -T table-tennis-backend uv run python -m jobs.schedule.job

run-video-analysis-job:
	docker compose exec -T table-tennis-backend uv run python -m jobs.video_analysis.job $(ARGS)

## ------------------  DB ------------------

up-db-container:
	docker compose up -d --build table-tennis-db

down-db-container:
	docker compose down table-tennis-db

restart-db-container: down-db-container up-db-container

log-db-container:
	docker logs table-tennis-db -f 

exec-db-container:
	docker exec -it table-tennis-db /bin/bash



log-frontend:
	docker logs table-tennis-frontend -f 

exec-backend:
	docker exec -it table-tennis-backend /bin/bash

exec-frontend:
	docker exec -it table-tennis-frontend /bin/bash

## ------------------  公開用 (docker-compose.prod.yaml)  ------------------

# 開発用 PC で実行する。開発用 DB の有効な参照サイトを公開用の一覧に書き出し、タグを付ける（push は手動）
# 例: make release VERSION=0.2.0
release:
	./scripts/release.sh $(VERSION)

# 例: make prod-deploy VERSION=0.2.0  (古いタグを指定すればロールバックになる)
prod-deploy:
	./scripts/deploy-prod.sh $(VERSION)

# logs / ps / down では APP_VERSION の値は使われないが、compose の必須変数なので仮の値を渡す
PROD_COMPOSE = APP_VERSION=unused docker compose --env-file .env.prod -f docker-compose.prod.yaml

prod-logs:
	$(PROD_COMPOSE) logs -f

prod-ps:
	$(PROD_COMPOSE) ps

prod-down:
	$(PROD_COMPOSE) down

# 公開用の日程を今すぐ収集する（開発用は run-schedule-job）
prod-run-schedule-job:
	$(PROD_COMPOSE) exec -T table-tennis-backend python -m jobs.schedule.job
