# 打法の姿勢分析（stroke_analysis）

卓球の動画から、選んだ選手のフォアハンドの姿勢を数値と骨格付きスロー動画にします。
Python の関数と、それを呼び出す `stroke` コマンドがあります。

- **処理はすべて手元のPCで行います。** 動画、切り出した画像、関節の座標を外部に送りません。
- **数値は2次元映像上の見かけの値です。** 実際の関節の角度や長さではありません。撮影角度が違う動画どうしの数値は、単純には比較できません。
- 対象はフォアハンドだけです。ボールの軌道、回転、ラケット面の角度は扱いません。

## ライセンスの注意

骨格推定に使う **Ultralytics YOLO の公開版は AGPL-3.0** です。このツールを配布したり、ネットワーク越しに他の人へ使わせたりする場合は、ソースコードの公開などの条件を確認してください（[Ultralytics のライセンス](https://www.ultralytics.com/license)）。
骨格推定の部品は差し替えられます（[別の骨格推定を使う](#別の骨格推定を使う)）。公開用の Docker イメージには、`jobs/.dockerignore` でこのフォルダを入れないようにしています。

## インストール

Ubuntu で確認しています。GPU は不要です。

```bash
sudo apt install ffmpeg
curl -LsSf https://astral.sh/uv/install.sh | sh   # uv が無い場合。終わったらターミナルを開き直す

cd jobs/stroke_analysis
uv sync
```

Python 3.12 と必要なライブラリは `uv sync` が用意します。以下のコマンドは、すべて `jobs/stroke_analysis` で実行します。

最初に `players` を実行したときだけ、モデルの重み（約50MB）を `data/models/` にダウンロードします。以降はインターネット接続なしで動きます。

## 使い方

動画1本につき、作業フォルダを1つ使います。`data/` は Git の対象外なので、動画も結果もここに置いてください。

### 1. 動画を変換する

```bash
uv run stroke prepare ~/Videos/match.mov data/match
```

mp4 と mov を、向きを直した H.264 の固定フレームレートの動画にします。スマホの HEVC や可変フレームレートにも対応します。60fps を超える動画は 60fps にします（`--fps` で変更できます）。

### 2. 選手に番号を付ける

```bash
uv run stroke players data/match --time 12
```

`data/match/players_12.000.jpg` を開き、分析する選手の番号を確かめます。対象の選手がほかの人と重なっていない時刻を選んでください。

### 3. 骨格を推定する

```bash
uv run stroke pose data/match --pick 12:3
```

12秒の画像の3番の人を、動画の前後へ追います。確信が持てないフレームは、別の人で埋めずに欠損にします。

見失った区間が表示されたら、その中の時刻で `players` を実行し、`--pick` を**追加**してやり直します。

```bash
uv run stroke players data/match --time 95
uv run stroke pose data/match --pick 12:3 --pick 95:2
```

骨格推定の結果は全員分を保存してあるので、2回目以降はすぐ終わります。別の人を追っているときも、正しい選手を `--pick` で追加すれば直せます。

### 4. スイングの候補を探す

```bash
uv run stroke detect data/match --hand right
```

利き手の手首が速く動いた場面を `candidates.csv` に、各場面のコマ送り画像を `frames/swing_番号.jpg` に出力します。黄色い枠のコマがピークです。

候補が多すぎる、または少なすぎるときは、`--height`（速さの下限、既定 4.5）、`--prominence`（ピークの高さ、既定 2.5）、`--distance-sec`（最短の間隔、既定 0.7秒）を変え、`--overwrite` を付けてやり直します。**`--overwrite` は、書き込んだラベルも消します。**

### 5. ラベルを書く

候補には、サーブ、素振り、歩行、球拾いも混ざります。コマ送り画像を見ながら `candidates.csv` を編集してください。

| 列 | 内容 |
|---|---|
| `id` | 番号 |
| `start_sec` / `end_sec` | 場面の開始と終了（秒） |
| `peak_sec` | 手首が最も速い時刻（秒）。**打球の瞬間の近似**なので、ずれていれば直す |
| `label` | フォアハンドなら `fh`。それ以外は空欄か、好きなメモ |

漏れた場面は行を追加します。`peak_sec` と `label` だけ書けば、番号、開始（0.5秒前）、終了（0.4秒後）は自動で補います。

```csv
id,start_sec,peak_sec,end_sec,label
1,11.767,12.267,12.667,fh
2,14.100,14.600,15.000,serve
,,31.4,,fh
```

### 6. 指標、集計、スロー動画を作る

```bash
uv run stroke metrics data/match
uv run stroke summary data/match
uv run stroke overlay data/match
```

`candidates.csv` を直したら、この3つだけをやり直します。結果は `data/match/forehand/` にできます。

| ファイル | 内容 |
|---|---|
| `metrics.csv` | 場面ごとの指標。計算できなかった値は空欄 |
| `summary.csv` | 指標ごとの場面数、中央値、四分位範囲（`q1`〜`q3`） |
| `forehand_slow.mp4` | `fh` の場面をつないだ骨格付きのスロー動画（0.25倍。`--speed` で変更） |

## 指標

「打つ前」（`before_`）はピークの0.3〜0.15秒前、「打つ瞬間」（`hit_`）はピークの前後0.05秒です。その範囲の各フレームで計算し、中央値を取ります。

| 列 | 計算 |
|---|---|
| `torso_length` | 両肩の中点と両腰の中点の距離（px）。前後1秒の中央値。長さの基準 |
| `*_hip_height` | 腰の中点と足首の中点の縦の差 ÷ 胴の長さ。小さいほど低い |
| `*_stance_width` | 両足首の距離 ÷ 胴の長さ |
| `*_knee_angle_left` / `right` | 腰・膝・足首の角度（度）。伸びきると180 |
| `*_elbow_angle` | 利き腕の肩・肘・手首の角度（度） |
| `max_wrist_speed` | 場面の開始から終了までの、肩の中点から見た利き手首の速さの最大値 ÷ 胴の長さ（1秒あたり） |

信頼度が0.5より低い関節は使わず、欠損にします（`--min-confidence`）。手首は速く動くとぶれて信頼度が下がるため、肘の角度と手首の速さは欠損になりやすい指標です。候補を探すときだけは、取りこぼしを減らすため下限を0.3にしています。

## Python から使う

```python
from stroke_analysis import (
    PlayerPick, prepare_video, list_players, estimate_pose,
    detect_swings, compute_metrics, render_overlay, summarize,
)

work = "data/match"
prepare_video("match.mov", work)
list_players(work, time_sec=12)
estimate_pose(work, [PlayerPick(12, 3)], on_progress=lambda done, total: None)
detect_swings(work, hand="right")
# ここで candidates.csv にラベルを書く
compute_metrics(work)
render_overlay(work, speed=0.25)
summary = summarize(work)
```

入力や手順の誤りは `StrokeAnalysisError` で知らせます。

## 別の骨格推定を使う

`common/backends/base.py` の `PoseBackend` の形（`name` と `detect(frame)`）のクラスを作り、`list_players` と `estimate_pose` の `backend` に渡します。`detect` は、写っている全員の枠と COCO の17関節を返します。コマンドからも使う場合は `common/backends/__init__.py` に登録します。

## 打法を増やす

`common/` はどの打法でも使う処理、`strokes/<打法>/` は打法ごとのラベル、時点、しきい値、指標です。`strokes/forehand/` と同じ形のフォルダを作り、`strokes/__init__.py` の `STROKES` に登録します。`common/` から `strokes/` は呼び出しません。

## 外部への通信

- Ultralytics と OpenVINO の利用状況の送信は、実行のたびに無効にします。`uv run stroke` を通さずに `yolo` コマンドなどを直接使う場合は対象外です。
- 通信するのは、`uv sync` と、初回のモデルのダウンロードだけです。

## テスト

```bash
uv run pytest
```
