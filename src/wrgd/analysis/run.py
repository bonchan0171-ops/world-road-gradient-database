"""ランナー向け・トレイルラン向け「走りの記録」の解析。

山モード（--mode hike）が登頂判定とコースタイムを主役にするのに対し、
こちらは走る人向けに分ける。

- ランナー（--mode run）: 坂道トレーニングとして見る。累積の登り、
  一番キツい坂、坂の分布（平坦／ゆるい／急）、1kmあたりの登りによる
  トレーニング評価（目安）。
- トレイルラン（--mode trail）: 累積標高とエフォートkmを主役にする。
  エフォートkmは「距離km＋累積標高m÷100」で、トレイルランニングで
  一般的に使われる実質距離の指標。急な下り（脚に来る下り）も出す。

一番キツい登り／急な下りは約300m窓の平均勾配で測る（山モードと同じ）。
坂の分布の区分は勾配の絶対値で、平坦3%未満・ゆるい3〜6%・急6%以上。
ビューアの勾配色（緑<3%・黄3〜6%・橙6〜9%・赤9%以上）と対応させた
目安であり、公式の基準ではない。
"""

from __future__ import annotations

from wrgd.models.run import GradientSection, RunSummary, TrailSummary
from wrgd.road.segment import RoadSegment

# 一番キツい坂を測る窓の長さ（m）と、窓として認める最低距離（m）。
_WINDOW_M = 300.0
_MIN_WINDOW_M = 100.0
# 坂の分布の区分名（ゆるい順）と、勾配絶対値の境界（%）。
SLOPE_BANDS = ("平坦", "ゆるい", "急")
_FLAT_MAX_PCT = 3.0
_GENTLE_MAX_PCT = 6.0
# 換算の基準（m）。
_TOKYO_TOWER_HEIGHT_M = 333.0


def _slope_band(gradient_pct: float) -> str:
    """勾配（%）から坂の分布の区分名を返す。"""
    steepness = abs(gradient_pct)
    if steepness < _FLAT_MAX_PCT:
        return "平坦"
    if steepness < _GENTLE_MAX_PCT:
        return "ゆるい"
    return "急"


def training_level(ascent_per_km: float) -> str:
    """1kmあたりの登り（m/km）から坂道トレーニング評価を返す（目安）。"""
    if ascent_per_km < 5.0:
        return "平坦中心"
    if ascent_per_km < 15.0:
        return "ゆるい坂練"
    if ascent_per_km < 30.0:
        return "しっかり坂練"
    return "激坂トレーニング"


def effort_km(distance_m: float, ascent_m: float) -> float:
    """エフォートkm（距離km＋累積標高m÷100）を返す。

    トレイルランニングで一般的な実質距離の指標。登り100mを
    平地1km分として数える。
    """
    return distance_m / 1000.0 + ascent_m / 100.0


def _cumulative(segment: RoadSegment) -> list[float]:
    cumulative = [0.0]
    for distance in segment.distances:
        cumulative.append(cumulative[-1] + distance)
    return cumulative


def _window_sections(
    cumulative: list[float],
    elevations: list[float],
) -> list[GradientSection]:
    """約300m窓ごとの区間一覧を返す（山モードと同じ窓の取り方）。"""
    sections: list[GradientSection] = []
    count = len(elevations)
    end = 0
    for start in range(count - 1):
        end = max(end, start + 1)
        while end < count - 1 and cumulative[end] - cumulative[start] < _WINDOW_M:
            end += 1
        distance = cumulative[end] - cumulative[start]
        if distance < _MIN_WINDOW_M:
            continue
        change = elevations[end] - elevations[start]
        sections.append(
            GradientSection(
                start_distance_m=cumulative[start],
                distance_m=distance,
                elevation_change_m=change,
                average_gradient_pct=change / distance * 100.0,
            )
        )
    return sections


def _steepest_climb(sections: list[GradientSection]) -> GradientSection | None:
    climbs = [s for s in sections if s.average_gradient_pct > 0]
    return max(climbs, key=lambda s: s.average_gradient_pct, default=None)


def _steepest_descent(sections: list[GradientSection]) -> GradientSection | None:
    descents = [s for s in sections if s.average_gradient_pct < 0]
    return min(descents, key=lambda s: s.average_gradient_pct, default=None)


def _slope_shares(segment: RoadSegment) -> dict[str, float]:
    """坂の分布（平坦・ゆるい・急の距離割合）を返す。"""
    band_distances = dict.fromkeys(SLOPE_BANDS, 0.0)
    for distance, gradient in zip(segment.distances, segment.gradients):
        band_distances[_slope_band(gradient)] += distance
    total = sum(band_distances.values())
    if total <= 0:
        return dict.fromkeys(SLOPE_BANDS, 0.0)
    return {band: distance / total for band, distance in band_distances.items()}


def analyze_run(segment: RoadSegment) -> RunSummary:
    """ルートを坂道トレーニングの記録として集計する（評価・区分は目安）。"""
    if len(segment.elevations) < 2:
        raise ValueError("run analysis needs at least 2 points.")
    cumulative = _cumulative(segment)
    distance_m = cumulative[-1]
    ascent = segment.total_ascent()
    ascent_per_km = ascent / (distance_m / 1000.0) if distance_m > 0 else 0.0
    return RunSummary(
        distance_m=distance_m,
        ascent_m=ascent,
        descent_m=segment.total_descent(),
        steepest_climb=_steepest_climb(
            _window_sections(cumulative, segment.elevations)
        ),
        slope_shares=_slope_shares(segment),
        training_level=training_level(ascent_per_km),
        ascent_per_km=ascent_per_km,
        tokyo_tower_count=ascent / _TOKYO_TOWER_HEIGHT_M,
    )


def analyze_trail(segment: RoadSegment) -> TrailSummary:
    """ルートをトレイルランの記録として集計する。"""
    elevations = segment.elevations
    if len(elevations) < 2:
        raise ValueError("trail analysis needs at least 2 points.")
    cumulative = _cumulative(segment)
    distance_m = cumulative[-1]
    ascent = segment.total_ascent()
    highest_index = max(range(len(elevations)), key=lambda i: elevations[i])
    sections = _window_sections(cumulative, elevations)
    return TrailSummary(
        distance_m=distance_m,
        ascent_m=ascent,
        descent_m=segment.total_descent(),
        effort_km=effort_km(distance_m, ascent),
        highest_elevation_m=elevations[highest_index],
        highest_distance_m=cumulative[highest_index],
        steepest_climb=_steepest_climb(sections),
        steepest_descent=_steepest_descent(sections),
    )
