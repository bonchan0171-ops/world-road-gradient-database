"""年間ふりかえり: 複数の活動記録をまとめて1年分を集計する。

GPXファイル（標高・時刻つき）とGoogleマップ タイムライン履歴JSONを
複数まとめて読み込み、年で絞って活動日数・総距離・累積登り/下り・
最高到達点・一番キツい坂・コーナー総数などを集計する。

見せ方の考え方は、年末に1年の活動を数字で振り返る各種サービスの
企画を参考にした（文章・画像・デザインの転載はしていない）。
換算（富士山・東京タワー・都市間距離）と称号は、楽しむための
目安であり、公式の格付けではない。

プライバシー: ファイルはローカルで読むだけで、位置データを外部へ
送信しない。集計結果にも座標や地名を含めない。標高取得は呼び出し側が
明示した場合のみ（CLIの ``--dem`` 指定時）。

日付の帰属（活動日・月・年）は日本時間（Asia/Tokyo）で判定する。
GPXの時刻は通常UTCで記録されるため、そのまま日付を取ると
日本時間の朝の活動が前日になってしまうためである。
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from wrgd.analysis.corners import analyze_corners
from wrgd.timeline import (
    TimelinePoint,
    cumulative_ascent,
    haversine_m,
    load_timeline,
    parse_time,
)

PRIVACY_NOTE = (
    "記録ファイルはこの端末の中だけで処理し、位置データを外部へ"
    "送信しません。集計にも座標や地名を含めません。"
)

# 換算の基準（公称値）。
FUJI_HEIGHT_M = 3776.0  # 富士山の標高
TOKYO_TOWER_HEIGHT_M = 333.0  # 東京タワーの高さ

# 総距離の都市間換算の目安（東京発、おおよその移動距離）。
# 道路・鉄道での移動距離を丸めた独自の目安であり、公式の距離ではない。
CITY_DISTANCE_LADDER: tuple[tuple[float, str], ...] = (
    (30.0, "東京〜横浜"),
    (100.0, "東京〜宇都宮"),
    (180.0, "東京〜静岡"),
    (250.0, "東京〜浜松"),
    (350.0, "東京〜名古屋"),
    (500.0, "東京〜大阪"),
    (700.0, "東京〜青森"),
    (800.0, "東京〜広島"),
    (1100.0, "東京〜福岡"),
)

# 称号のしきい値（楽しむための目安。公式の格付けではない）。
# (しきい値, 称号) を大きい順に並べる。
ASCENT_TITLES: tuple[tuple[float, str], ...] = (
    (FUJI_HEIGHT_M * 20, "富士山20個分の登り人"),
    (FUJI_HEIGHT_M * 10, "富士山10個分の登り人"),
    (FUJI_HEIGHT_M * 5, "富士山5個分の登り人"),
    (FUJI_HEIGHT_M, "富士山1個分の登り人"),
    (1000.0, "登りはじめの1,000m"),
)
DISTANCE_TITLES: tuple[tuple[float, str], ...] = (
    (5000.0, "地球一周の8分の1ランナー"),  # 地球一周約40,000kmの1/8
    (2000.0, "2,000kmの旅人"),
    (1000.0, "1,000kmの旅人"),
    (500.0, "500kmの旅人"),
    (100.0, "100kmの旅人"),
)
HAIRPIN_TITLES: tuple[tuple[int, str], ...] = (
    (500, "ヘアピンマスター"),
    (200, "ヘアピン職人"),
    (100, "ヘアピン好き"),
    (30, "コーナー好き"),
)

# 一番キツい坂を探す窓の長さ（m）と、窓として認める最小距離（m）。
STEEPEST_WINDOW_M = 300.0
STEEPEST_MIN_WINDOW_M = 200.0
# 記録の飛び（飛行機等や誤差）とみなして距離に数えない上限（m）。
_MAX_STEP_M = 100_000.0

_JST = ZoneInfo("Asia/Tokyo")


@dataclass(frozen=True)
class ActivityPoint:
    """活動記録の1点。"""

    latitude: float
    longitude: float
    elevation_m: float | None = None
    time: datetime | None = None


@dataclass
class Activity:
    """1ファイル分の活動記録。segmentsは経路のまとまり。"""

    source_name: str
    kind: str  # "gpx" または "timeline"
    segments: list[list[ActivityPoint]] = field(default_factory=list)


@dataclass(frozen=True)
class MonthRecap:
    """月ごとの内訳。"""

    month: int
    distance_m: float
    ascent_m: float
    active_days: int


@dataclass(frozen=True)
class Recap:
    """座標・地名を含まない年間集計結果。"""

    year: int | None
    file_count: int
    gpx_file_count: int
    active_days: int
    distance_m: float
    ascent_m: float
    descent_m: float
    has_elevation: bool
    highest_m: float | None
    steepest_gradient_percent: float | None
    corner_count: int
    hairpin_count: int
    months: tuple[MonthRecap, ...]
    titles: tuple[str, ...]
    timeless_points: int


def _local_name(tag: str) -> str:
    """名前空間を除いた要素名を返す。"""
    return tag.rsplit("}", 1)[-1]


def parse_gpx_activity(text: str, source_name: str = "") -> Activity:
    """GPX文字列から全トラックセグメント（標高・時刻つき）を読む。"""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"GPXとして読めませんでした: {error}") from error
    segments: list[list[ActivityPoint]] = []
    for segment_element in root.iter():
        if _local_name(segment_element.tag) not in ("trkseg", "rte"):
            continue
        points: list[ActivityPoint] = []
        for point_element in segment_element:
            if _local_name(point_element.tag) not in ("trkpt", "rtept"):
                continue
            try:
                latitude = float(point_element.get("lat", ""))
                longitude = float(point_element.get("lon", ""))
            except ValueError:
                continue
            if not (
                math.isfinite(latitude)
                and math.isfinite(longitude)
                and -90.0 <= latitude <= 90.0
                and -180.0 <= longitude <= 180.0
            ):
                continue
            elevation: float | None = None
            time: datetime | None = None
            for child in point_element:
                name = _local_name(child.tag)
                if name == "ele" and child.text:
                    try:
                        elevation = float(child.text)
                    except ValueError:
                        elevation = None
                elif name == "time" and child.text:
                    time = parse_time(child.text.strip())
            points.append(ActivityPoint(latitude, longitude, elevation, time))
        if points:
            segments.append(points)
    if not segments:
        raise ValueError("GPXに経路点が見つかりませんでした。")
    return Activity(source_name=source_name, kind="gpx", segments=segments)


def load_activity(path: str | Path) -> Activity:
    """GPXまたはタイムラインJSONを拡張子で判定して読み込む。"""
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix == ".gpx":
        text = file_path.read_text(encoding="utf-8", errors="replace")
        return parse_gpx_activity(text, source_name=file_path.name)
    if suffix == ".json":
        data = load_timeline(file_path)
        segments = [
            [
                ActivityPoint(point.latitude, point.longitude, None, point.time)
                for point in segment
            ]
            for segment in data.segments
        ]
        return Activity(source_name=file_path.name, kind="timeline", segments=segments)
    raise ValueError(
        f"対応していないファイル形式です: {file_path.name}"
        "（.gpx か、タイムライン履歴の .json を指定してください）"
    )


def city_distance_label(distance_km: float) -> str | None:
    """総距離を都市間距離の目安で表現する。30km未満は None。"""
    label: str | None = None
    for threshold, name in CITY_DISTANCE_LADDER:
        if distance_km >= threshold:
            label = name
    return f"{label}くらい" if label else None


def _pick_title(value: float, table: Sequence[tuple[float, str]]) -> str | None:
    for threshold, title in table:
        if value >= threshold:
            return title
    return None


def pick_titles(
    ascent_m: float, distance_m: float, hairpin_count: int
) -> tuple[str, ...]:
    """累積登り・総距離・ヘアピン数から称号（目安）を選ぶ。"""
    titles = [
        _pick_title(ascent_m, ASCENT_TITLES),
        _pick_title(distance_m / 1000.0, DISTANCE_TITLES),
        _pick_title(float(hairpin_count), HAIRPIN_TITLES),
    ]
    return tuple(title for title in titles if title is not None)


def _jst(time: datetime) -> datetime:
    return time.astimezone(_JST)


def _filter_year(
    segments: Iterable[Sequence[ActivityPoint]], year: int | None
) -> tuple[list[list[ActivityPoint]], int]:
    """年で絞り込む。時刻不明の点は年指定時に除外し、件数を返す。"""
    if year is None:
        return [list(segment) for segment in segments], 0
    kept_segments: list[list[ActivityPoint]] = []
    timeless = 0
    for segment in segments:
        kept: list[ActivityPoint] = []
        for point in segment:
            if point.time is None:
                timeless += 1
            elif _jst(point.time).year == year:
                kept.append(point)
        if kept:
            kept_segments.append(kept)
    return kept_segments, timeless


def _segment_distance_m(segment: Sequence[ActivityPoint]) -> float:
    distance = 0.0
    for previous, point in zip(segment, segment[1:], strict=False):
        step = haversine_m(
            TimelinePoint(previous.latitude, previous.longitude),
            TimelinePoint(point.latitude, point.longitude),
        )
        if step <= _MAX_STEP_M:
            distance += step
    return distance


def _segment_ascent_descent(
    segment: Sequence[ActivityPoint],
) -> tuple[float, float]:
    elevations: list[float] = [
        point.elevation_m for point in segment if point.elevation_m is not None
    ]
    ascent, descent = cumulative_ascent(elevations)
    return float(ascent), float(descent)


def _steepest_gradient(segment: Sequence[ActivityPoint]) -> float | None:
    """約300m窓の平均勾配（%）の最大値を返す。標高が無ければ None。"""
    points = [point for point in segment if point.elevation_m is not None]
    if len(points) < 2:
        return None
    cumulative = [0.0]
    for previous, point in zip(points, points[1:], strict=False):
        step = haversine_m(
            TimelinePoint(previous.latitude, previous.longitude),
            TimelinePoint(point.latitude, point.longitude),
        )
        cumulative.append(cumulative[-1] + min(step, _MAX_STEP_M))
    best: float | None = None
    end = 0
    for start in range(len(points)):
        end = max(end, start)
        while (
            end + 1 < len(points)
            and cumulative[end + 1] - cumulative[start] <= STEEPEST_WINDOW_M
        ):
            end += 1
        window = cumulative[end] - cumulative[start]
        if window < STEEPEST_MIN_WINDOW_M:
            continue
        start_ele = points[start].elevation_m
        end_ele = points[end].elevation_m
        assert start_ele is not None and end_ele is not None
        gradient = (end_ele - start_ele) / window * 100.0
        if best is None or gradient > best:
            best = gradient
    return best


def build_recap(
    activities: Sequence[Activity],
    year: int | None = None,
    elevation_fn: Callable[[float, float], float] | None = None,
) -> Recap:
    """複数ファイル分の活動記録を集計する。

    elevation_fn を渡した場合のみ、標高の無い点の標高を補う
    （CLIで ``--dem`` を明示したときだけ使う想定）。
    """
    distance = ascent = descent = 0.0
    highest: float | None = None
    steepest: float | None = None
    corner_count = hairpin_count = 0
    timeless = 0
    days: set[object] = set()
    month_distance: dict[int, float] = {}
    month_ascent: dict[int, float] = {}
    month_days: dict[int, set[object]] = {}
    has_elevation = False

    for activity in activities:
        segments, skipped = _filter_year(activity.segments, year)
        timeless += skipped
        for segment in segments:
            if elevation_fn is not None:
                segment = [
                    (
                        point
                        if point.elevation_m is not None
                        else ActivityPoint(
                            point.latitude,
                            point.longitude,
                            elevation_fn(point.latitude, point.longitude),
                            point.time,
                        )
                    )
                    for point in segment
                ]
            distance += _segment_distance_m(segment)
            seg_ascent, seg_descent = _segment_ascent_descent(segment)
            ascent += seg_ascent
            descent += seg_descent
            for point in segment:
                if point.elevation_m is not None:
                    has_elevation = True
                    if highest is None or point.elevation_m > highest:
                        highest = point.elevation_m
                if point.time is not None:
                    local = _jst(point.time)
                    days.add(local.date())
                    month_days.setdefault(local.month, set()).add(local.date())
            gradient = _steepest_gradient(segment)
            if gradient is not None and (steepest is None or gradient > steepest):
                steepest = gradient
            if activity.kind == "gpx" and len(segment) >= 3:
                summary = analyze_corners(
                    [(point.latitude, point.longitude) for point in segment]
                )
                corner_count += len(summary.corners)
                hairpin_count += sum(
                    1 for corner in summary.corners if corner.category == "hairpin"
                )
            # 月別内訳: ステップと登りを、終点の月へ帰属させる。
            for previous, point in zip(segment, segment[1:], strict=False):
                if point.time is None:
                    continue
                month = _jst(point.time).month
                step = haversine_m(
                    TimelinePoint(previous.latitude, previous.longitude),
                    TimelinePoint(point.latitude, point.longitude),
                )
                if step <= _MAX_STEP_M:
                    month_distance[month] = month_distance.get(month, 0.0) + step
            # 月別の登りは、月ごとに区切った標高列で累積する。
            month_elevations: dict[int, list[float]] = {}
            for point in segment:
                if point.time is not None and point.elevation_m is not None:
                    month_elevations.setdefault(_jst(point.time).month, []).append(
                        point.elevation_m
                    )
            for month, elevations in month_elevations.items():
                month_ascent[month] = (
                    month_ascent.get(month, 0.0) + cumulative_ascent(elevations)[0]
                )

    months = tuple(
        MonthRecap(
            month=month,
            distance_m=month_distance.get(month, 0.0),
            ascent_m=month_ascent.get(month, 0.0),
            active_days=len(month_days.get(month, set())),
        )
        for month in range(1, 13)
        if month in month_days or month in month_distance
    )
    return Recap(
        year=year,
        file_count=len(activities),
        gpx_file_count=sum(1 for activity in activities if activity.kind == "gpx"),
        active_days=len(days),
        distance_m=distance,
        ascent_m=ascent,
        descent_m=descent,
        has_elevation=has_elevation,
        highest_m=highest,
        steepest_gradient_percent=steepest,
        corner_count=corner_count,
        hairpin_count=hairpin_count,
        months=months,
        titles=pick_titles(ascent, distance, hairpin_count),
        timeless_points=timeless,
    )
