"""どの打法でも使う設定。打法ごとの値は strokes/<打法>/config.py に置く。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# 関節の信頼度がこの値より低ければ、計算にも描画にも使わない
MIN_KEYPOINT_CONFIDENCE = 0.5
# 候補を探すときだけ使う下限。速く動く手首は信頼度が下がるため、低めにして取りこぼしを減らす
DETECTION_MIN_CONFIDENCE = 0.3

# 胴の長さは、前後この秒数の中央値を使う
TORSO_WINDOW_SEC = 1.0

# スロー動画で見せる範囲（ピークの前後の秒数）。構えから振り終わりまで見えるよう、指標の計算範囲より長くする
OVERLAY_BEFORE_SEC = 1.0
OVERLAY_AFTER_SEC = 1.0

# 出力に必ず付ける注意書き
NOTE_2D = "2次元映像上の見かけの値。撮影角度が違う動画どうしの数値は単純には比較できない"

# モデルの重みと設定の置き場（Git の対象外）
DATA_DIR = Path(__file__).resolve().parents[3] / "data"
MODEL_DIR = DATA_DIR / "models"


@dataclass(frozen=True)
class SwingParams:
    """手首の速さから候補を探すときの設定。速さの単位は「胴の長さ/秒」。"""

    height: float
    prominence: float
    distance_sec: float
    smooth_window_sec: float
    smooth_order: int
    before_sec: float  # 候補の開始は、ピークの何秒前か
    after_sec: float  # 候補の終了は、ピークの何秒後か


@dataclass(frozen=True)
class TrackingParams:
    """選手の追跡の設定。迷ったときは、別の人を選ばず欠損にする。"""

    min_iou: float = 0.3  # 直前のフレームとの枠の重なり
    base_move: float = 0.15  # 見失った直後に許す移動（身長比）
    move_per_sec: float = 1.5  # 見失った時間に応じて増やす移動（身長比/秒）
    max_move: float = 1.0
    max_scale_change: float = 1.6  # 枠の高さの変化の上限（倍）
    max_color_distance: float = 0.55  # 続けて追えているときの服の色の違い
    max_color_distance_lost: float = 0.40  # 見失った後に再開するときの服の色の違い
    ambiguity_margin: float = 0.15  # 1位と2位の差がこれより小さければ欠損
    max_lost_sec: float = 3.0  # これより長く見失ったら、選び直しを待つ
    color_update: float = 0.02  # 照明の変化に合わせて服の色を更新する割合
