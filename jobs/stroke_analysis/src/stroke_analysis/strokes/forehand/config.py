"""フォアハンドの設定。"""

from stroke_analysis.common.config import SwingParams

NAME = "forehand"
LABEL = "fh"

# 30fps の動画での試作（平滑化の窓7フレーム）で76件の候補が出た値
SWING_PARAMS = SwingParams(
    height=4.5,
    prominence=2.5,
    distance_sec=0.7,
    smooth_window_sec=7 / 30,
    smooth_order=2,
    before_sec=0.5,
    after_sec=0.4,
)

# 打つ前：ピークの何秒前から何秒前までか
BEFORE_FROM_SEC = 0.3
BEFORE_TO_SEC = 0.15
# 打つ瞬間：ピークの前後何秒か
HIT_WINDOW_SEC = 0.05
