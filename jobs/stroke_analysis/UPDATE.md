# 直し方・更新のしかた

分析の結果を直す手順と、ツールを改善・更新する手順です。最初の使い方は [README.md](README.md) にあります。
コマンドは、すべて `jobs/stroke_analysis` で実行します。

## 分析の結果を直す

`./analyze.sh data/match` を実行し、メニューから選びます。同じことをコマンドでも実行できます。

| 直したいこと | メニュー | コマンド |
|---|---|---|
| 別の人を追っている、見失っている | 1 | `uv run stroke track data/match --pick 9:47:3` |
| フォアハンドを追加する・外す | 2 | `uv run stroke finish data/match --include 20,30 --exclude 15` |
| 打った瞬間（HIT）がずれている | 3 | `uv run stroke finish data/match --hit 28:341.74` |
| 候補に無いフォアハンドを追加する | なし | `uv run stroke finish data/match --add 6:12.4` |
| ゲームの時間や立ち位置が違う | 4 | `uv run stroke start 動画.mp4 data/match --range …` の後に `uv run stroke track data/match` |
| `candidates.csv` を直接編集した | 5 | `uv run stroke finish data/match` |
| スロー動画の前後を長くする | なし | `uv run stroke finish data/match --before 1.5 --after 2` |

- **直す順番**：選手（1）→ フォアハンド（2）→ 打った瞬間（3）の順に直してください。選手を直すと、候補の番号が変わることがあります。
- **引き継がれるもの**：選手を直しても、選んだフォアハンドと、直した打点は残ります。**番号は変わる**ので、一覧画像で確かめ直してください。
- **骨格推定のやり直し**：ゲームの時間を変えたときは、増えた部分だけを処理します。
- **範囲から外れた場面**：選んだフォアハンドが新しい範囲に入らないと、エラーになります。表示された時刻の場面を `candidates.csv` から消すか、範囲を直してください。

### 確かめること

1. スロー動画で、骨格が対象の選手に合っているか。
2. `HIT` の表示が打球の瞬間に合っているか。`HIT?` は、音で確かめられなかった場面です。
3. `metrics.csv` に、ほかの場面と大きく違う値が無いか（例: 肘が180°近い、膝が90°以下）。骨格のずれの可能性があります。

### 最初からやり直す

作業フォルダを消すと、変換した動画、骨格推定の結果、**付けたラベルもすべて消えます**。ラベルを残したいときは、先に `candidates.csv` と `choices.json` を別の場所に写してください。

## ツールを改善する

### 変更する場所

| 変えたいこと | ファイル（`src/stroke_analysis/` の中） |
|---|---|
| 候補の出やすさ、打つ前・打つ瞬間の時間幅 | `strokes/forehand/config.py` |
| フォアハンドの指標 | `strokes/forehand/metrics.py` |
| 打った瞬間の決め方 | `common/hits.py`（決め方）、`common/sounds.py`（音の取り出し） |
| 選手の追跡の厳しさ | `common/config.py` の `TrackingParams` |
| 確認用の画像を出す条件 | `common/review.py` |
| 骨格推定のモデル | `common/backends/ultralytics.py` |
| 新しい打法 | `strokes/` にフォルダを追加（README の「打法を増やす」） |

### 変更した後の手順

1. テストを実行します: `uv run pytest`
2. 確認済みの試合の作業フォルダを写し、**写したほうで**結果を比べます。

   ```bash
   cp -r data/match1 data/match1-test
   uv run stroke track data/match1-test
   uv run stroke finish data/match1-test
   diff data/match1/forehand/summary.csv data/match1-test/forehand/summary.csv
   ```

   選んだ場面の打点は引き継がれるので、**打点の決め方を変えたときは、この比較では違いが出ません**。写したほうの `candidates.csv` を消してから `track` を実行し、新しい `peak_sec` を、確認済みの時刻（元の `candidates.csv` の `label` が `fh` の行）と見比べてください。

3. 変わった値が、意図したものかを確かめてからコミットします。

変更した内容によって、やり直す所が違います。

| 変更した所 | やり直すコマンド |
|---|---|
| 指標、スロー動画 | `finish` |
| 候補の検出、打点の決め方、追跡 | `track` → `finish` |
| 音の取り出し（`sounds.py`） | 作業フォルダの `sounds.npz` を消して `start` → `track` → `finish` |
| 骨格推定のモデル | `start` → `track` → `finish`（骨格推定は最初から） |

### ライブラリとモデルを更新する

```bash
uv lock --upgrade && uv sync
uv run pytest
```

- テストは、Ultralytics と OpenVINO の利用状況の送信が無効のままかも確かめます。**失敗したら、その版では動画を処理しないでください。**
- モデルを替えるときは、公式ドキュメントで名前を確かめ、`common/backends/ultralytics.py` の `DEFAULT_MODEL` を変えます。
- 不具合が出たときは、`git checkout uv.lock && uv sync` で前の版に戻せます。

## 分かっている課題

- **打った瞬間の決め方**：1試合の手前側の6場面でしか確かめていません。同じ6場面を見て決めた方法なので、ほかの場面での正解率は不明です。
- **奥側の選手**：手前の選手に隠れやすく、別の人に移ることがあります。`--pick` を多めに指定する必要があります。
- **手首の欠損**：速く動く手首は信頼度が下がり、打つ瞬間の肘の角度が空欄になることがあります。
- **骨格のずれ**：ずれた場面を自動では除けません。スロー動画で確かめて外す必要があります。
