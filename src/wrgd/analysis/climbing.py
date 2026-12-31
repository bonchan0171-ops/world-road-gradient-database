"""ロッククライミング向け「アプローチと岩壁」の解析。

GPX軌跡を、岩場までの歩き（アプローチ）と岩壁区間に分けて集計する。

- 岩壁区間: 勾配100%以上（45度以上）の登りが連続する区間を
  つないだもののうち、標高差が最も大きい区間を岩壁とみなす推定。
  標高差5m未満の区間は岩壁とみなさない。
- 壁の傾き: 標高差÷水平距離から求めた角度で、55度未満を
  「スラブ（緩い）」、55度以上80度未満を「垂直に近い」、80度以上を
  「オーバーハング気味」とする目安区分。水平距離がほぼ進まない
  記録では角度が90度近くになるため、実際の壁がオーバーハング
  しているとは限らない。
- アプローチ: 岩壁区間の手前まで。一番キツい所は約100mの窓で
  平均勾配が最大の区間。所要時間は平地3km/h＋登り300mごとに
  1時間の概算（重い荷物を想定し、山の記録より遅め。休憩なし）。

いずれも軌跡と標高からの推定であり、実際の壁の傾きや登攀可否・
安全を保証しない。登る前の下調べの補助として使い、現地の情報や
ガイドブック等を優先すること。
"""

from __future__ import annotations

import math

from wrgd.models.climbing import ClimbingSummary, WallSection
from wrgd.models.hike import SteepSection
from wrgd.road.segment import RoadSegment

# 岩壁とみなす登りの勾配（%）と、最低限の標高差（m）。
_WALL_MIN_GRADIENT_PCT = 100.0
_WALL_MIN_HEIGHT_M = 5.0
# 傾きの目安区分の境界（度）。
_SLAB_MAX_DEG = 55.0
_VERTICAL_MAX_DEG = 80.0
# アプローチの一番キツい所を取る窓の長さ（m）と最低距離（m）。
_WINDOW_M = 100.0
_WINDOW_MIN_M = 30.0
# アプローチ所要時間の概算の係数。
_FLAT_SPEED_KMH = 3.0
_CLIMB_METERS_PER_HOUR = 300.0
# 換算の基準（m）。
_TOKYO_TOWER_HEIGHT_M = 333.0

DISCLAIMER = (
    "軌跡と標高からの推定であり、実際の壁の傾きや登攀可否・"
    "安全を保証しません。現地の情報やガイドブック等を優先してください。"
)


def wall_category(angle_deg: float) -> str:
    """壁の傾き（度）を目安区分の言葉にする。"""
    if angle_deg < _SLAB_MAX_DEG:
        return "スラブ（緩い）"
    if angle_deg < _VERTICAL_MAX_DEG:
        return "垂直に近い"
    return "オーバーハング気味"


def estimate_approach_time_hours(distance_m: float, ascent_m: float) -> float:
    """アプローチ所要時間の目安（時間）を概算する。

    平地3km/hで歩く時間に、登り300mごとに1時間を加える。
    重い荷物を想定した遅めの概算で、休憩は含まない。
    """
    return distance_m / 1000.0 / _FLAT_SPEED_KMH + ascent_m / _CLIMB_METERS_PER_HOUR


def _wall_range(
    cumulative: list[float],
    elevations: list[float],
) -> tuple[int, int] | None:
    """岩壁区間の (開始index, 終了index) を返す。なければ None。

    勾配100%以上の登りステップが連続する区間をつなぎ、標高差が
    最も大きい区間を選ぶ。標高差5m未満なら岩壁とみなさない。
    """
    merged: list[list[int]] = []
    for index in range(len(elevations) - 1):
        distance = cumulative[index + 1] - cumulative[index]
        gain = elevations[index + 1] - elevations[index]
        gradient = gain / distance * 100.0 if distance > 0 else math.inf
        if gain <= 0 or gradient < _WALL_MIN_GRADIENT_PCT:
            continue
        if merged and index <= merged[-1][1]:
            merged[-1][1] = index + 1
        else:
            merged.append([index, index + 1])
    candidates = [
        (start, end)
        for start, end in merged
        if elevations[end] - elevations[start] >= _WALL_MIN_HEIGHT_M
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda span: elevations[span[1]] - elevations[span[0]])


def _approach_steepest(
    cumulative: list[float],
    elevations: list[float],
    end_index: int,
) -> SteepSection | None:
    """アプローチ（0〜end_index）で約100m窓の平均勾配が最大の区間。"""
    best: SteepSection | None = None
    end = 0
    for start in range(end_index):
        end = max(end, start + 1)
        while end < end_index and cumulative[end] - cumulative[start] < _WINDOW_M:
            end += 1
        distance = cumulative[end] - cumulative[start]
        if distance < _WINDOW_MIN_M:
            continue
        gain = elevations[end] - elevations[start]
        gradient = gain / distance * 100.0
        if best is None or gradient > best.average_gradient_pct:
            best = SteepSection(
                start_distance_m=cumulative[start],
                distance_m=distance,
                elevation_gain_m=gain,
                average_gradient_pct=gradient,
            )
    if best is None or best.average_gradient_pct <= 0:
        return None
    return best


def analyze_climbing(segment: RoadSegment) -> ClimbingSummary:
    """軌跡をアプローチと岩壁に分けて集計する（推定・目安）。"""
    elevations = segment.elevations
    if len(elevations) < 2:
        raise ValueError("climbing analysis needs at least 2 points.")
    cumulative = [0.0]
    for distance in segment.distances:
        cumulative.append(cumulative[-1] + distance)

    wall_span = _wall_range(cumulative, elevations)
    wall: WallSection | None = None
    approach_end = len(elevations) - 1
    if wall_span is not None:
        start, end = wall_span
        approach_end = start
        horizontal = cumulative[end] - cumulative[start]
        height = elevations[end] - elevations[start]
        angle = math.degrees(math.atan2(height, horizontal))
        wall = WallSection(
            start_distance_m=cumulative[start],
            horizontal_distance_m=horizontal,
            height_m=height,
            angle_deg=angle,
            category=wall_category(angle),
        )

    approach_ascent = sum(
        max(0.0, elevations[i + 1] - elevations[i]) for i in range(approach_end)
    )
    approach_descent = sum(
        max(0.0, elevations[i] - elevations[i + 1]) for i in range(approach_end)
    )
    return ClimbingSummary(
        distance_m=cumulative[-1],
        ascent_m=segment.total_ascent(),
        descent_m=segment.total_descent(),
        approach_distance_m=cumulative[approach_end],
        approach_ascent_m=approach_ascent,
        approach_descent_m=approach_descent,
        approach_steepest=_approach_steepest(cumulative, elevations, approach_end),
        approach_time_hours=estimate_approach_time_hours(
            cumulative[approach_end], approach_ascent
        ),
        wall=wall,
        wall_tokyo_tower_count=(
            wall.height_m / _TOKYO_TOWER_HEIGHT_M if wall is not None else None
        ),
    )
