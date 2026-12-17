# 動画分析ジョブ

未解析の卓球動画からラリー区間を検出し、ラリーごとのクリップとポイント情報を生成します。
解析本体は `table_tennis_backend.video_analysis` にあり、このディレクトリはCLIだけを担当します。

## 実行例

LLMだけで解析します。

```bash
docker compose exec -T table-tennis-backend \
  uv run python -m jobs.video_analysis.job \
  --url 'https://youtu.be/VIDEO_ID' \
  --segmenter llm \
  --point-judge llm
```

Visionで区間を検出し、LLMでポイントを判定します。

```bash
docker compose exec -T table-tennis-backend \
  uv run python -m jobs.video_analysis.job \
  --url 'http://frontend/match/00000000-0000-0000-0000-000000000000/edit' \
  --segmenter vision \
  --point-judge llm
```

登録済みラリーと比較する場合は `--evaluate-match` に試合UUIDを渡します。

```bash
docker compose exec -T table-tennis-backend \
  uv run python -m jobs.video_analysis.job \
  --url 'https://youtu.be/VIDEO_ID' \
  --segmenter vision \
  --point-judge vision \
  --evaluate-match 54141756-a99c-47ce-8d4d-8c116da82d0a
```

成果物は既定で `/app/data/video-analysis/{run_id}/` に保存されます。

- `source/`: 入力動画
- `clips/`: ラリークリップ
- `rallies.json`: 共通形式の解析結果
- `evaluation.json`: `--evaluate-match` 指定時の比較結果

## 現時点の方式

- `llm` 区間検出: 時刻入りコンタクトシートを60秒単位で構造化判定
- `vision` 区間検出: 0.25秒間隔の動き量による再現可能なベースライン
- `llm` ポイント判定: ラリー前後の時刻入りフレームを構造化判定
- `vision` ポイント判定: OCR追加前の保守的ベースライン。裏付けのない値は `unknown`

LLM方式には `OPENAI_API_KEY` が必要です。モデルは `VIDEO_ANALYSIS_LLM_MODEL`、次に
`OPENAI_MODEL` の順で指定できます。
