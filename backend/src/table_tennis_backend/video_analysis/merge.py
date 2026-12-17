"""複数チャンクから得たラリー候補を統合する。"""

from table_tennis_backend.video_analysis.schemas import RallySegment


def merge_segments(segments: list[RallySegment], overlap_ratio: float = 0.5) -> list[RallySegment]:
    merged: list[RallySegment] = []
    for candidate in sorted(segments, key=lambda item: (item.start_sec, item.end_sec)):
        if not merged:
            merged.append(candidate)
            continue
        previous = merged[-1]
        overlap = max(0.0, min(previous.end_sec, candidate.end_sec) - max(previous.start_sec, candidate.start_sec))
        shorter = min(previous.end_sec - previous.start_sec, candidate.end_sec - candidate.start_sec)
        if shorter > 0 and overlap / shorter >= overlap_ratio:
            total_weight = previous.confidence + candidate.confidence or 1.0
            merged[-1] = RallySegment(
                start_sec=round(
                    (previous.start_sec * previous.confidence + candidate.start_sec * candidate.confidence) / total_weight,
                    3,
                ),
                end_sec=round(
                    (previous.end_sec * previous.confidence + candidate.end_sec * candidate.confidence) / total_weight,
                    3,
                ),
                confidence=max(previous.confidence, candidate.confidence),
                evidence=list(dict.fromkeys([*previous.evidence, *candidate.evidence])),
            )
        else:
            merged.append(candidate)
    return merged
