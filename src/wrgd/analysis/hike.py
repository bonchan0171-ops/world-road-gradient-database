"""ハイカー向け「山の記録」の解析。

登頂判定・急登区間・コースタイムはいずれも「目安」であり、
公式の山頂情報や登山計画の代わりにはならない。

- 登頂判定: ルート最高点が途中（最初でも最後でもない）にあり、
  そこまでに100m以上登り、その後50m以上下る形なら登頂とみなす。
- 急登区間: 約300mの窓で平均勾配15%以上の登りが続く区間。
  一番キツい登りは、約300mの窓の平均勾配が最大の区間。
- コースタイム: 平地4km/h＋登り300mごとに1時間の古典式による概算。
  休憩・下りの遅さ・道の状態は含まない。
"""

from __future__ import annotations

from wrgd.models.hike import HikeSummary, SteepSection
from wrgd.road.segment import RoadSegment

# 登頂判定のしきい値（推定）。
_SUMMIT_MIN_CLIMB_M = 100.0
_SUMMIT_MIN_DESCENT_M = 50.0
# 急登とみなす平均勾配（%）と、平均を取る窓の長さ（m）。
_STEEP_GRADIENT_PCT = 15.0
_WINDOW_M = 300.0
# コースタイム概算の古典式の係数。
_FLAT_SPEED_KMH = 4.0
_CLIMB_METERS_PER_HOUR = 300.0
# 換算の基準（m）。
_FUJI_HEIGHT_M = 3776.0
_TOKYO_TOWER_HEIGHT_M = 333.0


def estimate_course_time_hours(distance_m: float, ascent_m: float) -> float:
    """コースタイムの目安（時間）を古典式で概算する。

    平地4km/hで歩く時間に、登り300mごとに1時間を加える。
    休憩や下りの時間は含まない、あくまで目安である。
    """
    return distance_m / 1000.0 / _FLAT_SPEED_KMH + ascent_m / _CLIMB_METERS_PER_HOUR


def format_course_time(hours: float) -> str:
    """コースタイムを「約3時間20分」の形に整える。"""
    total_minutes = round(hours * 60)
    whole_hours, minutes = divmod(total_minutes, 60)
    if whole_hours and minutes:
        return f"約{whole_hours}時間{minutes}分"
    if whole_hours:
        return f"約{whole_hours}時間"
    return f"約{minutes}分"


def _window_sections(
    cumulative: list[float],
    elevations: list[float],
) -> list[tuple[int, int, float]]:
    """約300m窓ごとの (開始index, 終了index, 平均勾配%) を返す。

    各開始点から、距離が300m以上になる最初の点までを1つの窓とする。
    ルート末尾で300mに満たない窓は、100m以上あれば含める。
    """
    windows: list[tuple[int, int, float]] = []
    count = len(elevations)
    end = 0
    for start in range(count - 1):
        end = max(end, start + 1)
        while end < count - 1 and cumulative[end] - cumulative[start] < _WINDOW_M:
            end += 1
        distance = cumulative[end] - cumulative[start]
        if distance < 100.0:
            continue
        gradient = (elevations[end] - elevations[start]) / distance * 100.0
        windows.append((start, end, gradient))
    return windows


def _section(
    cumulative: list[float],
    elevations: list[float],
    start: int,
    end: int,
) -> SteepSection:
    distance = cumulative[end] - cumulative[start]
    gain = elevations[end] - elevations[start]
    return SteepSection(
        start_distance_m=cumulative[start],
        distance_m=distance,
        elevation_gain_m=gain,
        average_gradient_pct=gain / distance * 100.0 if distance > 0 else 0.0,
    )


def _steep_sections(
    cumulative: list[float],
    elevations: list[float],
    windows: list[tuple[int, int, float]],
) -> tuple[SteepSection, ...]:
    """平均勾配15%以上の窓を重なりでつないで急登区間にする。"""
    merged: list[list[int]] = []
    for start, end, gradient in windows:
        if gradient < _STEEP_GRADIENT_PCT:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    sections: list[SteepSection] = []
    for start, end in merged:
        # つないだ区間全体の平均が15%を下回る場合は、平均が上がる側の
        # 端を削って、区間としても平均15%以上になるようにする。
        while end - start > 1:
            section = _section(cumulative, elevations, start, end)
            if section.average_gradient_pct >= _STEEP_GRADIENT_PCT:
                break
            drop_start = _section(cumulative, elevations, start + 1, end)
            drop_end = _section(cumulative, elevations, start, end - 1)
            if drop_start.average_gradient_pct >= drop_end.average_gradient_pct:
                start += 1
            else:
                end -= 1
        section = _section(cumulative, elevations, start, end)
        if section.average_gradient_pct >= _STEEP_GRADIENT_PCT:
            sections.append(section)
    return tuple(sections)


def analyze_hike(segment: RoadSegment) -> HikeSummary:
    """ルートを山の記録として集計する（判定・推定は目安）。"""
    elevations = segment.elevations
    if len(elevations) < 2:
        raise ValueError("hike analysis needs at least 2 points.")
    cumulative = [0.0]
    for distance in segment.distances:
        cumulative.append(cumulative[-1] + distance)

    ascent = segment.total_ascent()
    descent = segment.total_descent()
    summit_index = max(range(len(elevations)), key=lambda i: elevations[i])
    summit_elevation = elevations[summit_index]
    # 登って下る形かどうか（最高点までの登りと、その後の下り）。
    climb_to_summit = summit_elevation - min(elevations[: summit_index + 1])
    descent_from_summit = summit_elevation - min(elevations[summit_index:])
    summit_reached = (
        0 < summit_index < len(elevations) - 1
        and climb_to_summit >= _SUMMIT_MIN_CLIMB_M
        and descent_from_summit >= _SUMMIT_MIN_DESCENT_M
    )

    windows = _window_sections(cumulative, elevations)
    steepest: SteepSection | None = None
    if windows:
        start, end, gradient = max(windows, key=lambda window: window[2])
        if gradient > 0:
            steepest = _section(cumulative, elevations, start, end)

    latitude, longitude = segment.coordinates[summit_index]
    return HikeSummary(
        distance_m=cumulative[-1],
        ascent_m=ascent,
        descent_m=descent,
        highest_elevation_m=summit_elevation,
        lowest_elevation_m=min(elevations),
        summit_reached=summit_reached,
        summit_elevation_m=summit_elevation,
        summit_distance_m=cumulative[summit_index],
        summit_latitude=latitude,
        summit_longitude=longitude,
        steepest_section=steepest,
        steep_sections=_steep_sections(cumulative, elevations, windows),
        course_time_hours=estimate_course_time_hours(cumulative[-1], ascent),
        fuji_count=ascent / _FUJI_HEIGHT_M,
        tokyo_tower_count=ascent / _TOKYO_TOWER_HEIGHT_M,
    )
