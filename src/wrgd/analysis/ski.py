"""スキー／スノーボード向け「滑走の記録」の解析。

滑走本数の判定と斜度の区分はいずれも「目安」であり、
スキー場公式のコース難易度表示の代わりにはならない。

- 滑走とリフトの分離: 標高が10m以上反転したら向きが変わったと
  みなして区間を切り分ける（小さな起伏や標高のノイズで本数が
  増えないようにするため）。下り区間のうち、標高差30m以上かつ
  距離100m以上のものを滑走1本と数え、上り区間はリフトとみなす。
- 一番急な斜面: 約100mの窓で平均斜度（度）が最大の下り区間。
  スキーでは勾配%より斜度（度）が一般的なため、度と%の両方を出す。
- 区分の目安: 20度未満を初級、20〜30度を中級、30度以上を上級と
  する。八方尾根スキー場の非公式コースガイド
  （https://www.hakuba-happo-one.com/courses/、2026年12月確認）で
  初級コースの最大斜度が18〜20度、上級コースが31〜37度と
  紹介されていることを参考にした推定であり、公式基準ではない。
- 斜度分布: 滑走区間を約30m窓の斜度で、ゆるやか（10度未満）・
  中くらい（10〜20度）・急（20〜30度）・とても急（30度以上）に
  分け、距離の割合で示す。
"""

from __future__ import annotations

import math

from wrgd.models.ski import SkiRun, SkiSummary, SlopeSection
from wrgd.road.segment import RoadSegment

# 向きの反転とみなす標高の戻り（m）。ノイズ対策のヒステリシス。
_REVERSAL_M = 10.0
# 滑走1本と数える最低の標高差（m）と距離（m）。
_MIN_RUN_DROP_M = 30.0
_MIN_RUN_DISTANCE_M = 100.0
# 一番急な斜面を測る窓の長さ（m）と、窓として認める最低距離（m）。
_SLOPE_WINDOW_M = 100.0
_SLOPE_MIN_WINDOW_M = 50.0
# 斜度分布を測る窓の長さ（m）。
_SHARE_WINDOW_M = 30.0
# 斜度分布の区分名（ゆるい順）。
SLOPE_BANDS = ("ゆるやか", "中くらい", "急", "とても急")


def slope_level(angle_deg: float) -> str:
    """斜度（度）から初級・中級・上級の目安区分を返す（推定）。"""
    if angle_deg < 20.0:
        return "初級"
    if angle_deg < 30.0:
        return "中級"
    return "上級"


def _slope_band(angle_deg: float) -> str:
    """斜度（度）から斜度分布の区分名を返す。"""
    if angle_deg < 10.0:
        return "ゆるやか"
    if angle_deg < 20.0:
        return "中くらい"
    if angle_deg < 30.0:
        return "急"
    return "とても急"


def _turning_points(elevations: list[float]) -> list[int]:
    """標高の向きが反転する点（山と谷）のindex一覧を返す。

    極値から10m以上戻ったら反転と確定する。最初と最後の点を含む。
    """
    points = [0]
    direction = 0  # 1=上り、-1=下り、0=未確定
    extreme = 0  # 現在の向きでの極値（山頂または谷底）のindex
    for index in range(1, len(elevations)):
        elevation = elevations[index]
        if direction == 0:
            if elevation - elevations[points[-1]] >= _REVERSAL_M:
                direction = 1
                extreme = index
            elif elevations[points[-1]] - elevation >= _REVERSAL_M:
                direction = -1
                extreme = index
        elif direction == 1:
            if elevation >= elevations[extreme]:
                extreme = index
            elif elevations[extreme] - elevation >= _REVERSAL_M:
                points.append(extreme)
                direction = -1
                extreme = index
        else:
            if elevation <= elevations[extreme]:
                extreme = index
            elif elevation - elevations[extreme] >= _REVERSAL_M:
                points.append(extreme)
                direction = 1
                extreme = index
    if points[-1] != len(elevations) - 1:
        points.append(len(elevations) - 1)
    return points


def _legs(
    cumulative: list[float],
    elevations: list[float],
) -> list[tuple[int, int]]:
    """反転点で切った区間（開始index, 終了index）の一覧を返す。

    隣り合う区間が同じ向き（小さな反転を挟んだだけ）の場合はつなぐ。
    """
    turns = _turning_points(elevations)
    legs: list[tuple[int, int]] = []
    for start, end in zip(turns, turns[1:]):
        if end <= start:
            continue
        change = elevations[end] - elevations[start]
        if legs:
            prev_start, prev_end = legs[-1]
            prev_change = elevations[prev_end] - elevations[prev_start]
            if (change > 0) == (prev_change > 0) and change != 0 and prev_change != 0:
                legs[-1] = (prev_start, end)
                continue
        legs.append((start, end))
    return legs


def _steepest_slope(
    cumulative: list[float],
    elevations: list[float],
    run_spans: list[tuple[int, int]],
) -> SlopeSection | None:
    """滑走区間の中で約100m窓の平均斜度が最大の区間を返す。"""
    best: SlopeSection | None = None
    for span_start, span_end in run_spans:
        end = span_start
        for start in range(span_start, span_end):
            end = max(end, start + 1)
            while (
                end < span_end and cumulative[end] - cumulative[start] < _SLOPE_WINDOW_M
            ):
                end += 1
            distance = cumulative[end] - cumulative[start]
            if distance < _SLOPE_MIN_WINDOW_M:
                continue
            drop = elevations[start] - elevations[end]
            if drop <= 0:
                continue
            gradient = drop / distance * 100.0
            angle = math.degrees(math.atan(drop / distance))
            if best is None or angle > best.average_angle_deg:
                best = SlopeSection(
                    start_distance_m=cumulative[start],
                    distance_m=distance,
                    vertical_drop_m=drop,
                    average_gradient_pct=gradient,
                    average_angle_deg=angle,
                    level=slope_level(angle),
                )
    return best


def _slope_shares(
    cumulative: list[float],
    elevations: list[float],
    run_spans: list[tuple[int, int]],
) -> dict[str, float]:
    """滑走区間の斜度分布（距離割合）を返す。"""
    band_distances = dict.fromkeys(SLOPE_BANDS, 0.0)
    for span_start, span_end in run_spans:
        for index in range(span_start, span_end):
            # 前後約15mの窓で斜度を測り、点ごとのノイズをならす。
            start = index
            while (
                start > span_start
                and cumulative[index] - cumulative[start] < _SHARE_WINDOW_M / 2
            ):
                start -= 1
            end = index + 1
            while (
                end < span_end
                and cumulative[end] - cumulative[index + 1] < _SHARE_WINDOW_M / 2
            ):
                end += 1
            window = cumulative[end] - cumulative[start]
            drop = elevations[start] - elevations[end]
            angle = (
                math.degrees(math.atan(max(drop, 0.0) / window)) if window > 0 else 0.0
            )
            band_distances[_slope_band(angle)] += (
                cumulative[index + 1] - cumulative[index]
            )
    total = sum(band_distances.values())
    if total <= 0:
        return dict.fromkeys(SLOPE_BANDS, 0.0)
    return {band: distance / total for band, distance in band_distances.items()}


def analyze_ski(segment: RoadSegment) -> SkiSummary:
    """ルートを滑走の記録として集計する（判定・区分は目安）。"""
    elevations = segment.elevations
    if len(elevations) < 2:
        raise ValueError("ski analysis needs at least 2 points.")
    cumulative = [0.0]
    for distance in segment.distances:
        cumulative.append(cumulative[-1] + distance)

    runs: list[SkiRun] = []
    run_spans: list[tuple[int, int]] = []
    lift_count = 0
    for start, end in _legs(cumulative, elevations):
        distance = cumulative[end] - cumulative[start]
        change = elevations[end] - elevations[start]
        if change < 0:
            drop = -change
            if drop >= _MIN_RUN_DROP_M and distance >= _MIN_RUN_DISTANCE_M:
                runs.append(
                    SkiRun(
                        start_distance_m=cumulative[start],
                        distance_m=distance,
                        vertical_drop_m=drop,
                        average_angle_deg=math.degrees(math.atan(drop / distance)),
                    )
                )
                run_spans.append((start, end))
        elif change >= _MIN_RUN_DROP_M and distance >= _MIN_RUN_DISTANCE_M:
            lift_count += 1

    return SkiSummary(
        run_count=len(runs),
        lift_count=lift_count,
        ski_distance_m=sum(run.distance_m for run in runs),
        vertical_drop_m=sum(run.vertical_drop_m for run in runs),
        runs=tuple(runs),
        longest_run=max(runs, key=lambda run: run.distance_m, default=None),
        steepest_slope=_steepest_slope(cumulative, elevations, run_spans),
        slope_shares=_slope_shares(cumulative, elevations, run_spans),
    )
