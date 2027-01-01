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

最初に `start` か `players` を実行したときだけ、モデルの重み（約50MB）を `data/models/` にダウンロードします。以降はインターネット接続なしで動きます。

## 試合1本を分析する

15〜30分の試合を、3つのコマンドで分析します。間に2回、画像を見て番号を選ぶ作業があります。
`data/` は Git の対象外なので、動画も結果もここに置いてください。作業フォルダは動画1本につき1つです。

### 1. 骨格を推定する（放置でよい）

動画を見て、ゲームごとの時間と、**分析する選手がその間にいる側**（`near`: 手前側、`far`: 奥側）を書きます。

```bash
uv run stroke start ~/Videos/match.mp4 data/match \
  --range far=0:05-4:20 --range near=4:45-7:25 --range far=7:45-10:50
```

CPU だけで動かすため、範囲の長さと同じくらいの時間がかかります。途中で止めても、同じコマンドで続きから再開します。範囲を変えて実行し直したときも、増えた部分だけを処理します。

終わると、ゲームごとに1枚、人物に番号を付けた画像ができます。

### 2. 選手を選ぶ

表示された画像を開き、分析する選手の番号を `--pick 時刻:番号` で指定します。**選ぶのは、すべての画像で同じ1人です。** 番号は画像ごとに左から付け直すので、同じ人でも変わります。

```bash
uv run stroke track data/match --hand right --pick 0:42:3 --pick 5:10:4 --pick 8:01:2
```

- 対象の選手が写っていない画像は、番号を `0` にします（例: `--pick 0:42:0`）。
- 長く見失った所や、別の人に移った疑いがある所があれば、確認用の画像を最大10枚作ります。番号を `--pick` で追加してやり直すと、結果が良くなります。前回までの指定は覚えているので、**追加分だけ**書きます。間違えたときは、同じ時刻をもう一度指定すると置き換わります。
- すべてに答える必要はありません。見失った所は欠損のままになり、別の人では埋めません。

同時に、利き手の手首が速く動いた場面を候補にして、12件ずつ並べた一覧を `data/match/pages/` に作ります。大きい画像は `data/match/frames/swing_番号.jpg` です。黄色い枠のコマが打った瞬間です（決め方は[打った瞬間の決め方](#打った瞬間の決め方)）。

### 3. フォアハンドを選んで仕上げる

候補には、サーブ、素振り、歩行、球拾いも混ざります。一覧を見て、フォアハンドの番号を指定します。

```bash
uv run stroke finish data/match --ids 1,2,8-10,15
```

- 全部を選ばなくても構いません。傾向を見るなら、手前側と奥側でそれぞれ20〜30場面が目安です。
- 候補に漏れた場面は、打った瞬間の時刻で追加します（例: `--add 6:12.4`）。追加した場面にも番号が付きます。
- `--ids` は毎回、選ぶ番号を**すべて**書きます。書かなかった番号は対象から外れます。
- `candidates.csv` を直接編集したときは、`--ids` を付けずに実行します。
- スロー動画は、各場面のピークの前後1秒ずつを見せます。長くするときは `--before 1.5 --after 2` のように秒数を指定します。指標の計算には影響しません。

結果は `data/match/forehand/` にできます。**手前側と奥側は、写る角度と大きさが違うため、分けて集計します。**

| ファイル | 内容 |
|---|---|
| `metrics.csv` | 場面ごとの指標。計算できなかった値は空欄 |
| `summary.csv` | 立ち位置と指標ごとの場面数、中央値、四分位範囲（`q1`〜`q3`） |
| `forehand_slow_near.mp4` / `forehand_slow_far.mp4` | 選んだ場面をつないだ骨格付きのスロー動画（0.25倍。`--speed` で変更） |

最初の1本は、スロー動画で骨格が選手に合っているかを確かめてください。

### candidates.csv を直接編集する

| 列 | 内容 |
|---|---|
| `id` | 番号 |
| `start_sec` / `end_sec` | 場面の開始と終了（秒） |
| `peak_sec` | 打った瞬間（秒）。**推定なので、ずれていれば直す** |
| `hit_by` | 打った瞬間の決め方。`sound`: 打球音、`speed`: 手首の速さ、`user`: 手で指定。編集しなくてよい |
| `label` | フォアハンドなら `fh`。それ以外は空欄か、好きなメモ |

行を追加するときは `peak_sec` と `label` だけ書けば、番号、開始（0.5秒前）、終了（0.4秒後）は自動で補います。

### 打った瞬間の決め方

手首が最も速い時刻は、テイクバックや振り終わりになることが多く、そのままでは打点になりません。そこで、**その前後1秒に鳴った短い音のうち、手首が最も速いもの**を打点にします。台で弾む音、相手の打球音、隣の台の音も混ざるので、音の強さでは選びません。

- 合う音が無い場面や、音声の無い動画では、手首が最も速い時刻のままにし、画像に `?` を付けます。この場面は特に、打点が合っているかを確かめてください。
- 打点がずれていると、「打つ前」と「打つ瞬間」の指標も違う時点の値になります。集計の前に、スロー動画の `HIT` の表示が打球に合っているかを確かめてください。
- 周りの音が大きく、かえって合わないときは、`track` に `--no-sound` を付けます。

この方法は、1試合の手前側の6場面で確かめただけです。

## 工程ごとに実行する

短い動画や、途中の設定を変えたいときは、工程を1つずつ実行できます。この方法では、手前側と奥側を分けません。

```bash
uv run stroke prepare 動画.mov data/clip                 # 変換（HEVC、回転、可変フレームレートに対応）
uv run stroke players data/clip --time 12                # 人物に番号を付けた画像
uv run stroke pose data/clip --pick 12:3                 # 骨格推定と追跡。--pick は毎回すべて書く
uv run stroke detect data/clip --hand right              # 候補の検出
#   candidates.csv の label 欄に fh と書く
uv run stroke metrics data/clip
uv run stroke summary data/clip
uv run stroke overlay data/clip
```

候補が多すぎる、または少なすぎるときは、`detect` の `--height`（速さの下限、既定 3.0）、`--prominence`（ピークの高さ、既定 1.5）、`--distance-sec`（最短の間隔、既定 0.7秒）を変え、`--overwrite` を付けてやり直します。**`detect --overwrite` は、書き込んだラベルも消します。**

60fps を超える動画は 60fps に変換します（`prepare --fps` で変更できます）。

## 指標

「打つ前」（`before_`）は打った瞬間（`peak_sec`）の0.3〜0.15秒前、「打つ瞬間」（`hit_`）はその前後0.05秒です。その範囲の各フレームで計算し、中央値を取ります。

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
from stroke_analysis import GameRange, PlayerPick, start_match, track_match, finish_match

work = "data/match"
start_match("match.mp4", work, [GameRange("far", 5, 260), GameRange("near", 285, 445)])
track_match(work, hand="right", picks=[PlayerPick(42, 3), PlayerPick(310, 4)])
result = finish_match(work, ids=[1, 2, 8])
```

工程ごとの関数は `prepare_video`、`list_players`、`estimate_pose`、`detect_swings`、`compute_metrics`、`render_overlay`、`summarize` です。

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
