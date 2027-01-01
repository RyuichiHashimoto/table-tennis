"""フォアハンドの設定。"""

from stroke_analysis.common.config import SwingParams

NAME = "forehand"
LABEL = "fh"

# 平滑化の窓は、30fps の動画で7フレーム分。
# 試作の値（height=4.5、prominence=2.5）では候補が少なすぎる動画があったため、低めにして取りこぼしを減らす。
# 増えた不要な候補は、利用者がラベルを付けるときに除く
SWING_PARAMS = SwingParams(
    height=3.0,
    prominence=1.5,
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
