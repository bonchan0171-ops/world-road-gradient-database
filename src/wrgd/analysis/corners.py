"""コーナー（カーブ）の検出。オートバイのライダー向け解析。

ルート座標列を一定間隔にリサンプリングして平滑化し（GPSのブレ対策）、
進行方向の変化を測る。同じ向きの変化が続く区間を1つのコーナーとして
まとめ、変化量の合計がしきい値以上のものをコーナーと数える。

きつさの区分は変化量（角度）による推定であり、公式の格付けではない。
しきい値の根拠は次のとおり。

- 30度未満: 平滑化後も残るGPSのブレや緩い進路変更と区別しにくいため
  コーナーと数えない。
- 30〜60度: 緩やか（gentle）。はっきり向きが変わるが穏やかなカーブ。
- 60〜90度: 中（medium）。直角に近づくカーブ。
- 90〜135度: 急（sharp）。直角を超えるカーブ。
- 135度以上: ヘアピン（hairpin）。進行方向がほぼ反転する折り返し。

長い緩やかなカーブでも角度が積み上がることがあるため、半径の目安
（radius_m）も併せて返す。半径が小さいほどきついカーブである。
"""

from __future__ import annotations

import math
from typing import Sequence

from wrgd.geometry.distance import EARTH_RADIUS, calculate_distance
from wrgd.models.corner import Corner, CornerSummary

Coordinate = tuple[float, float]

# リサンプリング間隔（m）。GPS記録の点間隔のばらつきをならす。
_DEFAULT_SPACING_M = 20.0
# コーナーと数える最小の方向変化量（度）。
_DEFAULT_MIN_ANGLE_DEG = 30.0
# グループ開始・継続を判定する1点あたりの最小変化量（度）。
_TURN_EPSILON_DEG = 2.0
# 同方向の変化の間に許容する直進・微小変化の点数（平滑化後の値）。
_MAX_STRAIGHT_POINTS = 12
# 同方向の変化同士を1つのコーナーに統合する最大の間隔（m）。
# 点間隔の粗い記録では1つのカーブの変化が頂点ごとに分かれるため。
# 間隔以内の同方向カーブが連続する場合は1つにまとまる（推定）。
_MAX_MERGE_GAP_M = 500.0
# 平滑化の移動平均の半幅（リサンプリング点数）。
_SMOOTH_HALF_WINDOW = 3

# (角度下限, 区分) を大きい順に並べる。
_CATEGORY_THRESHOLDS: tuple[tuple[float, str], ...] = (
    (135.0, "hairpin"),
    (90.0, "sharp"),
    (60.0, "medium"),
    (30.0, "gentle"),
)


def categorize_corner(angle_deg: float) -> str:
    """方向変化量（度）からきつさの区分（推定）を返す。"""
    for threshold, category in _CATEGORY_THRESHOLDS:
        if angle_deg >= threshold:
            return category
    return "gentle"


def _resample(
    coordinates: Sequence[Coordinate],
    spacing_m: float,
) -> tuple[list[Coordinate], list[float]]:
    """座標列を等間隔にリサンプリングし、累積距離も返す。"""
    points: list[Coordinate] = []
    cumulative: list[float] = []
    total = 0.0
    next_mark = 0.0
    for index in range(len(coordinates) - 1):
        start = coordinates[index]
        end = coordinates[index + 1]
        segment = calculate_distance(start[0], start[1], end[0], end[1])
        if segment == 0.0:
            continue
        while next_mark <= total + segment:
            ratio = (next_mark - total) / segment
            points.append(
                (
                    start[0] + (end[0] - start[0]) * ratio,
                    start[1] + (end[1] - start[1]) * ratio,
                )
            )
            cumulative.append(next_mark)
            next_mark += spacing_m
        total += segment
    if not points or cumulative[-1] < total:
        points.append(coordinates[-1])
        cumulative.append(total)
    return points, cumulative


def _to_local_meters(
    points: Sequence[Coordinate],
) -> list[tuple[float, float]]:
    """緯度経度を先頭点基準の平面座標（東, 北）[m]に変換する。"""
    origin_lat, origin_lon = points[0]
    meters_per_degree = EARTH_RADIUS * math.radians(1.0)
    cos_lat = math.cos(math.radians(origin_lat))
    return [
        (
            (lon - origin_lon) * cos_lat * meters_per_degree,
            (lat - origin_lat) * meters_per_degree,
        )
        for lat, lon in points
    ]


def _smooth(
    local: list[tuple[float, float]],
    half_window: int,
) -> list[tuple[float, float]]:
    """移動平均で座標のブレを抑える。端点は窓を縮めて平均する。"""
    smoothed: list[tuple[float, float]] = []
    for index in range(len(local)):
        start = max(0, index - half_window)
        end = min(len(local), index + half_window + 1)
        window = local[start:end]
        smoothed.append(
            (
                sum(point[0] for point in window) / len(window),
                sum(point[1] for point in window) / len(window),
            )
        )
    return smoothed


def _signed_turns(local: list[tuple[float, float]]) -> list[float]:
    """各内点での進行方向の変化量（度、左が正）を返す。"""
    headings: list[float] = []
    for index in range(len(local) - 1):
        dx = local[index + 1][0] - local[index][0]
        dy = local[index + 1][1] - local[index][1]
        headings.append(math.degrees(math.atan2(dy, dx)))
    turns: list[float] = []
    for index in range(len(headings) - 1):
        turn = (headings[index + 1] - headings[index] + 180.0) % 360.0 - 180.0
        turns.append(turn)
    return turns


def detect_corners(
    coordinates: Sequence[Coordinate],
    *,
    spacing_m: float = _DEFAULT_SPACING_M,
    min_angle_deg: float = _DEFAULT_MIN_ANGLE_DEG,
) -> list[Corner]:
    """ルート座標列（緯度, 経度）からコーナーを検出する。"""
    if len(coordinates) < 3 or spacing_m <= 0:
        return []

    points, cumulative = _resample(coordinates, spacing_m)
    if len(points) < 3:
        return []
    local = _smooth(_to_local_meters(points), _SMOOTH_HALF_WINDOW)
    turns = _signed_turns(local)
    # turns[i] は points[i + 1] での変化量。

    # 同方向の変化が続く区間（start, end）を集める。
    groups: list[tuple[int, int]] = []
    index = 0
    while index < len(turns):
        if abs(turns[index]) < _TURN_EPSILON_DEG:
            index += 1
            continue
        sign = 1.0 if turns[index] > 0 else -1.0
        start = index
        end = index
        straight = 0
        cursor = index + 1
        while cursor < len(turns):
            turn = turns[cursor]
            if turn * sign >= _TURN_EPSILON_DEG:
                end = cursor
                straight = 0
            elif abs(turn) < _TURN_EPSILON_DEG:
                straight += 1
                if straight > _MAX_STRAIGHT_POINTS:
                    break
            else:
                break
            cursor += 1

        groups.append((start, end))
        index = end + 1

    # 間隔の近い同方向グループを統合する（粗い点間隔の記録対策）。
    merged: list[tuple[int, int]] = []
    for start, end in groups:
        if merged:
            prev_start, prev_end = merged[-1]
            gap_m = cumulative[start + 1] - cumulative[prev_end + 1]
            same_direction = (sum(turns[prev_start : prev_end + 1]) > 0) == (
                sum(turns[start : end + 1]) > 0
            )
            if same_direction and gap_m <= _MAX_MERGE_GAP_M:
                merged[-1] = (prev_start, end)
                continue
        merged.append((start, end))

    corners: list[Corner] = []
    for start, end in merged:
        group = turns[start : end + 1]
        total_angle = sum(group)
        if abs(total_angle) >= min_angle_deg:
            apex_offset = max(range(len(group)), key=lambda i: abs(group[i]))
            apex_index = start + apex_offset + 1
            arc_m = cumulative[end + 1] - cumulative[start + 1]
            angle = abs(total_angle)
            radius = arc_m / math.radians(angle) if angle > 0 else float("inf")
            corners.append(
                Corner(
                    distance_m=cumulative[apex_index],
                    latitude=points[apex_index][0],
                    longitude=points[apex_index][1],
                    direction="left" if total_angle > 0 else "right",
                    angle_deg=angle,
                    category=categorize_corner(angle),
                    radius_m=radius,
                )
            )
    return corners


def analyze_corners(
    coordinates: Sequence[Coordinate],
    *,
    spacing_m: float = _DEFAULT_SPACING_M,
    min_angle_deg: float = _DEFAULT_MIN_ANGLE_DEG,
) -> CornerSummary:
    """コーナー一覧と集計（総数・ヘアピン数・左右・ワインディング度）を返す。"""
    total_distance = sum(
        calculate_distance(
            coordinates[index][0],
            coordinates[index][1],
            coordinates[index + 1][0],
            coordinates[index + 1][1],
        )
        for index in range(len(coordinates) - 1)
    )
    corners = detect_corners(
        coordinates,
        spacing_m=spacing_m,
        min_angle_deg=min_angle_deg,
    )
    return CornerSummary(corners=tuple(corners), total_distance_m=total_distance)
