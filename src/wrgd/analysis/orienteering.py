"""オリエンテーリング向け「走りの振り返り」の解析。

GPX軌跡から走った距離・累積登り・所要時間・平均ペースを集計し、
GPXのウェイポイント（wpt）をコントロールとみなして軌跡を
レッグ（コントロール間の区間）に分ける。レッグごとに直線距離・
走行距離・迂回率（走行距離÷直線距離）・登り・所要時間・ペースを
出す。一番迂回したレッグは迂回率が最大のもの、一番キツかった
レッグは走行距離1kmあたりの登り（m/km）が最大のものとする
（どちらも振り返りの目安）。

コントロールの通過点は、軌跡上でコントロールに最も近い点を
順番に探して決める推定であり、実際にパンチした時刻・地点とは
限らない。スタートとフィニッシュは軌跡の始点・終点とし、
ウェイポイントが始点・終点の近く（30m以内）にある場合は
その名前を使う。ウェイポイントがない場合は全体集計のみ返す。

公式の成績・ラップ解析ではない試算である。考え方は
オリエンテーリング大会支援ツール Handrail
（https://handrail.irohaori.work/ ）の「走ったあとの振り返り」を
参考にしたが、文章・画像・デザイン・コードは転載していない。
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from wrgd.models.orienteering import (
    ControlPoint,
    LegSummary,
    OrienteeringSummary,
)
from wrgd.road.segment import RoadSegment
from wrgd.timeline import parse_time

# スタート／フィニッシュと同一とみなすウェイポイントの近さ（m）。
_ENDPOINT_NEAR_M = 30.0
# 直線距離がこの値未満のレッグは迂回率を出さない（m）。
_MIN_STRAIGHT_M = 1.0

DISCLAIMER = (
    "公式の成績・ラップ解析ではない試算です。"
    "コントロールの通過点は軌跡上で最も近い点からの推定で、"
    "実際にパンチした時刻・地点とは限りません。"
)


def _haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """2点間の距離（m、球面近似）。"""
    radius = 6_371_000.0
    rad = math.pi / 180.0
    d_lat = (b[0] - a[0]) * rad
    d_lon = (b[1] - a[1]) * rad
    h = (
        math.sin(d_lat / 2) ** 2
        + math.cos(a[0] * rad) * math.cos(b[0] * rad) * math.sin(d_lon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(h))


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def load_gpx_orienteering_inputs(
    path: str | Path,
) -> tuple[list[ControlPoint], list[datetime | None]]:
    """GPXからコントロール（wpt）と軌跡点の時刻を読む。

    軌跡点は最初のトラックセグメント（trkseg）の trkpt で、
    通常のルート読み込み（GPXReader）と同じ範囲。時刻は
    軌跡点と同じ順序・同じ件数のリストで、無い点は None。
    GPXとして読めない場合は空のコントロールと空の時刻を返す
    （全体集計だけでも続けられるようにするため）。
    """
    try:
        root = ET.parse(Path(path)).getroot()
    except (ET.ParseError, OSError):
        return [], []
    controls: list[ControlPoint] = []
    for element in root.iter():
        if _local_name(element.tag) != "wpt":
            continue
        lat = element.get("lat")
        lon = element.get("lon")
        if lat is None or lon is None:
            continue
        try:
            latitude = float(lat)
            longitude = float(lon)
        except ValueError:
            continue
        name = ""
        for child in element:
            if _local_name(child.tag) == "name" and child.text:
                name = child.text.strip()
                break
        controls.append(
            ControlPoint(
                name=name or str(len(controls) + 1),
                latitude=latitude,
                longitude=longitude,
            )
        )
    times: list[datetime | None] = []
    for element in root.iter():
        if _local_name(element.tag) != "trkseg":
            continue
        for point in element:
            if _local_name(point.tag) != "trkpt":
                continue
            time: datetime | None = None
            for child in point:
                if _local_name(child.tag) == "time" and child.text:
                    time = parse_time(child.text.strip())
                    break
            times.append(time)
        break
    return controls, times


def _duration_s(
    times: list[datetime | None] | None, start: int, end: int
) -> float | None:
    """軌跡点 start から end までの所要時間（秒）。取れなければ None。"""
    if not times or start >= len(times) or end >= len(times):
        return None
    begin = times[start]
    finish = times[end]
    if begin is None or finish is None:
        return None
    seconds = (finish - begin).total_seconds()
    return seconds if seconds >= 0 else None


def _pace_s_per_km(duration_s: float | None, distance_m: float) -> float | None:
    if duration_s is None or distance_m <= 0:
        return None
    return duration_s / (distance_m / 1000.0)


def format_duration(duration_s: float) -> str:
    """所要時間（秒）を「1時間23分45秒」形式にする。"""
    total = int(round(duration_s))
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}時間{minutes:02d}分{seconds:02d}秒"
    return f"{minutes}分{seconds:02d}秒"


def format_pace(pace_s_per_km: float) -> str:
    """ペース（秒/km）を「6:30/km」形式にする。"""
    total = int(round(pace_s_per_km))
    minutes, seconds = divmod(total, 60)
    return f"{minutes}:{seconds:02d}/km"


def _leg_boundaries(
    segment: RoadSegment, controls: list[ControlPoint]
) -> list[tuple[str, int, tuple[float, float]]]:
    """レッグの境界（名前、軌跡点インデックス、直線距離用の座標）一覧。

    スタート（軌跡の始点）→各コントロール→フィニッシュ（終点）。
    コントロールの通過点は前の境界以降で最も近い軌跡点を探す。
    始点・終点の近くにあるウェイポイントはスタート／フィニッシュの
    名前として使い、重複する境界は作らない。
    """
    coordinates = segment.coordinates
    boundaries: list[tuple[str, int, tuple[float, float]]] = [
        ("スタート", 0, coordinates[0])
    ]
    search_from = 0
    for control in controls:
        target = (control.latitude, control.longitude)
        index = min(
            range(search_from, len(coordinates)),
            key=lambda i: _haversine_m(coordinates[i], target),
        )
        search_from = index
        if index == 0 and _haversine_m(coordinates[0], target) <= _ENDPOINT_NEAR_M:
            boundaries[0] = (control.name, 0, target)
            continue
        if index == boundaries[-1][1]:
            # 同じ軌跡点に重なるコントロールは名前だけ差し替える。
            boundaries[-1] = (control.name, index, target)
            continue
        boundaries.append((control.name, index, target))
    last_index = len(coordinates) - 1
    if boundaries[-1][1] == last_index:
        if _haversine_m(coordinates[-1], boundaries[-1][2]) > _ENDPOINT_NEAR_M:
            boundaries.append(("フィニッシュ", last_index, coordinates[-1]))
    else:
        boundaries.append(("フィニッシュ", last_index, coordinates[-1]))
    return boundaries


def _build_legs(
    segment: RoadSegment,
    controls: list[ControlPoint],
    times: list[datetime | None] | None,
) -> tuple[LegSummary, ...]:
    boundaries = _leg_boundaries(segment, controls)
    cumulative = [0.0]
    for distance in segment.distances:
        cumulative.append(cumulative[-1] + distance)
    legs: list[LegSummary] = []
    for number, ((from_name, start, from_coord), (to_name, end, to_coord)) in enumerate(
        zip(boundaries, boundaries[1:]), start=1
    ):
        run_distance = cumulative[end] - cumulative[start]
        straight = _haversine_m(from_coord, to_coord)
        ascent = sum(
            max(0.0, segment.elevations[i + 1] - segment.elevations[i])
            for i in range(start, end)
        )
        descent = sum(
            max(0.0, segment.elevations[i] - segment.elevations[i + 1])
            for i in range(start, end)
        )
        duration = _duration_s(times, start, end)
        legs.append(
            LegSummary(
                index=number,
                from_name=from_name,
                to_name=to_name,
                straight_distance_m=straight,
                run_distance_m=run_distance,
                detour_ratio=(
                    run_distance / straight if straight >= _MIN_STRAIGHT_M else None
                ),
                ascent_m=ascent,
                descent_m=descent,
                duration_s=duration,
                pace_s_per_km=_pace_s_per_km(duration, run_distance),
                climb_per_km=(
                    ascent / (run_distance / 1000.0) if run_distance > 0 else 0.0
                ),
            )
        )
    return tuple(legs)


def analyze_orienteering(
    segment: RoadSegment,
    controls: list[ControlPoint] | None = None,
    times: list[datetime | None] | None = None,
) -> OrienteeringSummary:
    """軌跡をオリエンテーリングの振り返りとして集計する（試算）。

    Args:
        segment: 解析済みの軌跡（標高つき）。
        controls: コントロールとみなすウェイポイント。なければ
            レッグ解析はせず全体集計のみ。
        times: 軌跡点ごとの時刻（segment と同じ件数）。なければ
            所要時間・ペースは出さない。
    """
    if len(segment.elevations) < 2:
        raise ValueError("orienteering analysis needs at least 2 points.")
    if times is not None and len(times) != len(segment.coordinates):
        times = None
    distance_m = segment.total_distance()
    duration = _duration_s(times, 0, len(segment.coordinates) - 1)
    legs = _build_legs(segment, controls, times) if controls else ()
    detoured = [leg for leg in legs if leg.detour_ratio is not None]
    straight_total = sum(leg.straight_distance_m for leg in legs) if legs else None
    return OrienteeringSummary(
        distance_m=distance_m,
        ascent_m=segment.total_ascent(),
        descent_m=segment.total_descent(),
        duration_s=duration,
        pace_s_per_km=_pace_s_per_km(duration, distance_m),
        control_count=len(controls) if controls else 0,
        legs=legs,
        most_detoured_leg=(
            max(detoured, key=lambda leg: leg.detour_ratio or 0.0) if detoured else None
        ),
        toughest_leg=(max(legs, key=lambda leg: leg.climb_per_km) if legs else None),
        straight_distance_m=straight_total,
        overall_detour_ratio=(
            distance_m / straight_total
            if straight_total and straight_total >= _MIN_STRAIGHT_M
            else None
        ),
    )
