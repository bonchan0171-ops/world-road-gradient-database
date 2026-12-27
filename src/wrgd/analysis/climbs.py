"""登り区間（峠）の検出とカテゴリ分け。

カテゴリ分けはツール・ド・フランスで使われる考え方を参考にした
「目安」であり、公式の格付けではない。スコアは
距離（km）× 平均勾配（%）で求め、しきい値は次のとおり。

- HC: 100以上
- 1級: 60以上
- 2級: 40以上
- 3級: 20以上
- 4級: 10以上
- それ未満: カテゴリ外
"""

from __future__ import annotations

from wrgd.models.climb import Climb
from wrgd.road.segment import RoadSegment

# (スコア下限, カテゴリ) を大きい順に並べる。
_CATEGORY_THRESHOLDS: tuple[tuple[float, str], ...] = (
    (100.0, "HC"),
    (60.0, "1"),
    (40.0, "2"),
    (20.0, "3"),
    (10.0, "4"),
)


def categorize_climb(distance_m: float, average_gradient_pct: float) -> str:
    """距離と平均勾配からカテゴリ（目安）を返す。"""
    score = climb_score(distance_m, average_gradient_pct)
    for threshold, category in _CATEGORY_THRESHOLDS:
        if score >= threshold:
            return category
    return "uncategorized"


def climb_score(distance_m: float, average_gradient_pct: float) -> float:
    """カテゴリ分け用スコア（距離km × 平均勾配%）を返す。"""
    return distance_m / 1000.0 * average_gradient_pct


def detect_climbs(
    segment: RoadSegment,
    *,
    min_gain_m: float = 50.0,
    min_distance_m: float = 500.0,
    min_average_gradient_pct: float = 3.0,
    max_descent_m: float = 30.0,
    max_gap_m: float = 1000.0,
) -> list[Climb]:
    """ルートから登り区間を検出する。

    上り区間同士の間に小さな下り・平坦（標高差 ``max_descent_m`` 以内、
    距離 ``max_gap_m`` 以内）があっても1つの登りにまとめる。
    正味標高差・距離・平均勾配がしきい値未満の区間はノイズとして除く。
    """
    elevations = segment.elevations
    if len(elevations) < 2:
        return []

    cumulative = [0.0]
    for distance in segment.distances:
        cumulative.append(cumulative[-1] + distance)

    # 上り（標高が増える）区間の開始・終了インデックスを集める。
    up_runs: list[tuple[int, int]] = []
    index = 0
    while index < len(elevations) - 1:
        if elevations[index + 1] > elevations[index]:
            start = index
            while (
                index < len(elevations) - 1
                and elevations[index + 1] > elevations[index]
            ):
                index += 1
            up_runs.append((start, index))
        else:
            index += 1

    # 小さな下り・平坦をはさんだ上り区間を統合する。
    merged: list[tuple[int, int]] = []
    for start, end in up_runs:
        if merged:
            prev_start, prev_end = merged[-1]
            gap_distance = cumulative[start] - cumulative[prev_end]
            gap_descent = elevations[prev_end] - elevations[start]
            if gap_distance <= max_gap_m and gap_descent <= max_descent_m:
                merged[-1] = (prev_start, end)
                continue
        merged.append((start, end))

    climbs: list[Climb] = []
    for start, end in merged:
        distance = cumulative[end] - cumulative[start]
        gain = elevations[end] - elevations[start]
        if distance < min_distance_m or gain < min_gain_m:
            continue
        average_gradient = gain / distance * 100.0 if distance > 0 else 0.0
        if average_gradient < min_average_gradient_pct:
            continue
        total_ascent = sum(
            max(0.0, elevations[i + 1] - elevations[i]) for i in range(start, end)
        )
        max_gradient = max(segment.gradients[start:end], default=0.0)
        climbs.append(
            Climb(
                start_index=start,
                end_index=end,
                start_distance_m=cumulative[start],
                distance_m=distance,
                elevation_gain_m=gain,
                total_ascent_m=total_ascent,
                average_gradient_pct=average_gradient,
                max_gradient_pct=max_gradient,
                score=climb_score(distance, average_gradient),
                category=categorize_climb(distance, average_gradient),
            )
        )
    return climbs
