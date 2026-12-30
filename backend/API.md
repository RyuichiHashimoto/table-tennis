# TT Analyzer API (FastAPI)

## Run

```bash
docker compose up api
```

- Base URL: `http://localhost:8000`
- Docs: `http://localhost:8000/docs`

## Main endpoints

- `GET /health`
- `GET /status`
- `GET /matches`
- `POST /matches`
- `GET /matches/{match_id}/rallies`
- `POST /matches/{match_id}/rallies`
- `DELETE /matches/{match_id}/rallies/last`
- `GET /matches/{match_id}/summary`
- `GET /matches/{match_id}/analysis/scoring-patterns`
- `GET /videos`
- `POST /videos/info` (YouTube の動画の URL だけを受け付ける)
- `POST /videos/download` (同上)
- `POST /videos/segments/save`
- `GET /video-playlists`
- `POST /video-playlists` (YouTube の再生リストの URL だけを受け付ける)
- `PUT /video-playlists/{playlist_id}` (同上)
- `POST /video-playlists/{playlist_id}/refresh` (動画の一覧を YouTube から取り直す)
- `DELETE /video-playlists/{playlist_id}`
- `POST /analysis/extract-match-segments`
- `POST /analysis/detect-set-boundaries`
- `POST /clips/export-segments`
- `POST /clips/export-rallies`
- `POST /clips/export-rally`
- `POST /clips/export-sets-from-rallies`
- `POST /clips/export-sets-from-boundaries`

## CORS

`CORS_ALLOW_ORIGINS` env var (comma separated) can be used to set allowed origins.
Default: `*`
