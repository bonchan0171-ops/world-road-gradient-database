"""Googleマップ タイムライン履歴の取り込み。

対応形式（Googleは公式スキーマを公開していないため、実ファイルの
構造調査に基づく。2024年以降タイムラインは端末保存に移行した）:

- Android端末書き出し ``Timeline.json``:
  ``semanticSegments`` / ``rawSignals``。座標は ``"35.0°, 139.0°"`` 形式。
- iOS端末書き出し ``location-history.json``:
  ルートが配列、座標は ``"geo:35.0,139.0"`` 形式、数値は文字列、
  経路点の時刻は ``durationMinutesOffsetFromStartTime``。
- 旧Google Takeout ``Records.json``:
  ``locations`` 配列、``latitudeE7`` / ``longitudeE7``。
- 旧Google Takeout Semantic Location History 月次ファイル:
  ``timelineObjects`` の ``activitySegment`` / ``placeVisit``。

プライバシー: このモジュールはファイルをローカルで読むだけで、
位置データを外部へ送信しない。地名・場所名は保持せず、
集計結果にも座標や地名を含めない。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

PRIVACY_NOTE = (
    "位置履歴はこの端末の中だけで処理し、外部へ送信しません。"
    "地名・場所名は読み取らず、集計にも座標を含めません。"
)

_COORD_RE = re.compile(
    r"^\s*(?:geo:)?\s*(-?\d+(?:\.\d+)?)\s*°?\s*,\s*(-?\d+(?:\.\d+)?)\s*°?\s*$"
)


@dataclass(frozen=True)
class TimelinePoint:
    """タイムラインの1点。"""

    latitude: float
    longitude: float
    time: datetime | None = None


@dataclass
class TimelineData:
    """取り込んだタイムライン。segmentsは移動経路のまとまり。"""

    format_name: str
    segments: list[list[TimelinePoint]] = field(default_factory=list)
    visit_count: int = 0
    skipped: int = 0

    @property
    def points(self) -> list[TimelinePoint]:
        """全経路点を時刻順に返す。"""
        merged = [point for segment in self.segments for point in segment]
        return sorted(
            merged,
            key=lambda point: point.time or datetime.min.replace(tzinfo=UTC),
        )


@dataclass(frozen=True)
class TimelineSummary:
    """座標・地名を含まない集計結果。"""

    format_name: str
    point_count: int
    segment_count: int
    visit_count: int
    distance_m: float
    active_days: int
    start: datetime | None
    end: datetime | None


def _valid(latitude: float, longitude: float) -> bool:
    return (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90.0 <= latitude <= 90.0
        and -180.0 <= longitude <= 180.0
        and not (latitude == 0.0 and longitude == 0.0)
    )


def parse_coordinate(value: Any) -> tuple[float, float] | None:
    """各種座標表現を (緯度, 経度) に変換する。不正なら None。"""
    if isinstance(value, str):
        match = _COORD_RE.match(value)
        if not match:
            return None
        latitude, longitude = float(match.group(1)), float(match.group(2))
    elif isinstance(value, dict):
        raw_lat = value.get("latitude", value.get("lat"))
        raw_lon = value.get("longitude", value.get("lng", value.get("lon")))
        if raw_lat is None or raw_lon is None:
            nested = value.get("latLng", value.get("LatLng"))
            return parse_coordinate(nested) if nested is not None else None
        try:
            latitude, longitude = float(raw_lat), float(raw_lon)
        except (TypeError, ValueError):
            return None
    else:
        return None
    return (latitude, longitude) if _valid(latitude, longitude) else None


def _e7(value: Any, limit: float) -> float | None:
    """E7形式（度×10^7）の座標を変換する。符号なし32bitラップにも対応。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if abs(number) > limit * 1e7:
        number -= 2**32
    result = number / 1e7
    return result if abs(result) <= limit else None


def parse_time(value: Any) -> datetime | None:
    """ISO 8601文字列やミリ秒epochを datetime に変換する。"""
    if value is None:
        return None
    if isinstance(value, (int, float)) or (
        isinstance(value, str) and value.strip().isdigit()
    ):
        try:
            return datetime.fromtimestamp(float(value) / 1000.0, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _point(
    coordinate: tuple[float, float] | None, time: datetime | None
) -> TimelinePoint | None:
    if coordinate is None:
        return None
    return TimelinePoint(coordinate[0], coordinate[1], time)


def _parse_semantic_segments(segments: list[Any], data: TimelineData) -> None:
    """Android/iOS端末書き出しの semanticSegments を読む。"""
    for segment in segments:
        if not isinstance(segment, dict):
            data.skipped += 1
            continue
        start = parse_time(segment.get("startTime"))
        path = segment.get("timelinePath")
        if isinstance(path, list) and path:
            points: list[TimelinePoint] = []
            for entry in path:
                if not isinstance(entry, dict):
                    data.skipped += 1
                    continue
                time = parse_time(entry.get("time"))
                if time is None and start is not None:
                    offset = entry.get("durationMinutesOffsetFromStartTime")
                    try:
                        minutes = float(offset) if offset is not None else 0.0
                        time = start + timedelta(minutes=minutes)
                    except (TypeError, ValueError):
                        time = start
                point = _point(parse_coordinate(entry.get("point")), time)
                if point is None:
                    data.skipped += 1
                else:
                    points.append(point)
            if points:
                data.segments.append(points)
            continue
        if isinstance(segment.get("visit"), dict):
            # 滞在地点の座標・地名は保持せず、件数だけ数える。
            data.visit_count += 1
            continue
        activity = segment.get("activity")
        if isinstance(activity, dict):
            end = parse_time(segment.get("endTime"))
            points = [
                point
                for point in (
                    _point(parse_coordinate(activity.get("start")), start),
                    _point(parse_coordinate(activity.get("end")), end),
                )
                if point is not None
            ]
            if len(points) == 2:
                data.segments.append(points)
            else:
                data.skipped += 1
            continue
        data.skipped += 1


def _parse_raw_signals(signals: list[Any], data: TimelineData) -> None:
    """経路が無い場合の補助として rawSignals の位置を読む。"""
    if data.segments:
        return
    points: list[TimelinePoint] = []
    for signal in signals:
        if not isinstance(signal, dict):
            continue
        position = signal.get("position")
        if not isinstance(position, dict):
            continue
        coordinate = parse_coordinate(position.get("LatLng", position.get("latLng")))
        point = _point(coordinate, parse_time(position.get("timestamp")))
        if point is not None:
            points.append(point)
    if points:
        points.sort(key=lambda p: p.time or datetime.min.replace(tzinfo=UTC))
        data.segments.append(points)


def _parse_records(locations: list[Any], data: TimelineData) -> None:
    """旧Takeout Records.json の locations を読む。"""
    points: list[TimelinePoint] = []
    for entry in locations:
        if not isinstance(entry, dict):
            data.skipped += 1
            continue
        latitude = _e7(entry.get("latitudeE7"), 90.0)
        longitude = _e7(entry.get("longitudeE7"), 180.0)
        if latitude is None or longitude is None or not _valid(latitude, longitude):
            data.skipped += 1
            continue
        time = parse_time(entry.get("timestamp", entry.get("timestampMs")))
        points.append(TimelinePoint(latitude, longitude, time))
    if points:
        points.sort(key=lambda p: p.time or datetime.min.replace(tzinfo=UTC))
        # 6時間以上空いたら別の移動として分ける。
        current = [points[0]]
        for previous, point in zip(points, points[1:], strict=False):
            if (
                previous.time is not None
                and point.time is not None
                and point.time - previous.time > timedelta(hours=6)
            ):
                data.segments.append(current)
                current = []
            current.append(point)
        data.segments.append(current)


def _parse_timeline_objects(objects: list[Any], data: TimelineData) -> None:
    """旧Takeout Semantic Location History の timelineObjects を読む。"""
    for item in objects:
        if not isinstance(item, dict):
            data.skipped += 1
            continue
        if isinstance(item.get("placeVisit"), dict):
            data.visit_count += 1
            continue
        segment = item.get("activitySegment")
        if not isinstance(segment, dict):
            data.skipped += 1
            continue
        duration = segment.get("duration", {})
        start = parse_time(duration.get("startTimestamp"))
        end = parse_time(duration.get("endTimestamp"))
        points: list[TimelinePoint] = []
        waypoint_path = segment.get("waypointPath", {})
        waypoints = (
            waypoint_path.get("waypoints", [])
            if isinstance(waypoint_path, dict)
            else []
        )
        for waypoint in waypoints:
            if not isinstance(waypoint, dict):
                continue
            latitude = _e7(waypoint.get("latE7"), 90.0)
            longitude = _e7(waypoint.get("lngE7"), 180.0)
            if latitude is not None and longitude is not None:
                points.append(TimelinePoint(latitude, longitude, start))
        if not points:
            for key, time in (("startLocation", start), ("endLocation", end)):
                location = segment.get(key, {})
                if not isinstance(location, dict):
                    continue
                latitude = _e7(location.get("latitudeE7"), 90.0)
                longitude = _e7(location.get("longitudeE7"), 180.0)
                if latitude is not None and longitude is not None:
                    points.append(TimelinePoint(latitude, longitude, time))
        if points:
            data.segments.append(points)
        else:
            data.skipped += 1


def parse_timeline(payload: Any) -> TimelineData:
    """JSONとして読み込んだ内容から形式を判定して取り込む。"""
    if isinstance(payload, list):
        data = TimelineData("iOS端末書き出し（location-history.json）")
        _parse_semantic_segments(payload, data)
    elif isinstance(payload, dict) and isinstance(
        payload.get("semanticSegments"), list
    ):
        data = TimelineData("Android端末書き出し（Timeline.json）")
        _parse_semantic_segments(payload["semanticSegments"], data)
        signals = payload.get("rawSignals")
        if isinstance(signals, list):
            _parse_raw_signals(signals, data)
    elif isinstance(payload, dict) and isinstance(payload.get("locations"), list):
        data = TimelineData("旧Takeout Records.json")
        _parse_records(payload["locations"], data)
    elif isinstance(payload, dict) and isinstance(payload.get("timelineObjects"), list):
        data = TimelineData("旧Takeout Semantic Location History")
        _parse_timeline_objects(payload["timelineObjects"], data)
    else:
        raise ValueError(
            "Googleマップ タイムラインの形式として認識できませんでした。"
            "端末書き出し（Timeline.json / location-history.json）か、"
            "旧Takeoutの Records.json / Semantic Location History を"
            "指定してください。"
        )
    if not data.segments:
        raise ValueError("移動経路が見つかりませんでした。")
    return data


def load_timeline(path: str | Path) -> TimelineData:
    """タイムラインJSONファイルをローカルで読み込む。"""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"JSONとして読めませんでした: {error}") from error
    return parse_timeline(payload)


def haversine_m(a: TimelinePoint, b: TimelinePoint) -> float:
    """2点間の距離（m）。"""
    radius = 6_371_000.0
    lat1, lat2 = math.radians(a.latitude), math.radians(b.latitude)
    d_lat = lat2 - lat1
    d_lon = math.radians(b.longitude - a.longitude)
    value = (
        math.sin(d_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(value))


def filter_period(
    data: TimelineData,
    start: datetime | None = None,
    end: datetime | None = None,
) -> TimelineData:
    """期間で絞り込む。時刻不明の点は期間指定時に除外する。"""
    if start is None and end is None:
        return data
    segments: list[list[TimelinePoint]] = []
    for segment in data.segments:
        kept = [
            point
            for point in segment
            if point.time is not None
            and (start is None or point.time >= start)
            and (end is None or point.time <= end)
        ]
        if kept:
            segments.append(kept)
    return TimelineData(data.format_name, segments, data.visit_count, data.skipped)


def thin_segments(
    segments: list[list[TimelinePoint]], max_points: int = 20000
) -> list[list[TimelinePoint]]:
    """描画・解析用に点数を上限まで間引く（等間隔サンプリング）。"""
    total = sum(len(segment) for segment in segments)
    if total <= max_points or max_points < 2:
        return segments
    step = math.ceil(total / max_points)
    thinned: list[list[TimelinePoint]] = []
    for segment in segments:
        kept = segment[::step]
        if segment and kept[-1] is not segment[-1]:
            kept.append(segment[-1])
        thinned.append(kept)
    return thinned


def summarize(data: TimelineData) -> TimelineSummary:
    """総距離・移動日数などを集計する（座標・地名は含まない）。"""
    distance = 0.0
    days: set[Any] = set()
    times: list[datetime] = []
    for segment in data.segments:
        for previous, point in zip(segment, segment[1:], strict=False):
            step = haversine_m(previous, point)
            # 記録の飛び（飛行機等や誤差）は距離に数えない。
            if step <= 100_000:
                distance += step
        for point in segment:
            if point.time is not None:
                times.append(point.time)
                days.add(point.time.date())
    return TimelineSummary(
        format_name=data.format_name,
        point_count=sum(len(segment) for segment in data.segments),
        segment_count=len(data.segments),
        visit_count=data.visit_count,
        distance_m=distance,
        active_days=len(days),
        start=min(times) if times else None,
        end=max(times) if times else None,
    )


def cumulative_ascent(
    elevations: list[float], threshold_m: float = 3.0
) -> tuple[float, float]:
    """標高列から累積登り・下りを出す（小さな上下はノイズとして除く）。"""
    ascent = descent = 0.0
    if not elevations:
        return ascent, descent
    reference = elevations[0]
    for elevation in elevations[1:]:
        diff = elevation - reference
        if diff >= threshold_m:
            ascent += diff
            reference = elevation
        elif diff <= -threshold_m:
            descent += -diff
            reference = elevation
    return ascent, descent
