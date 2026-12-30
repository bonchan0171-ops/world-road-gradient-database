"""Googleマップ タイムライン取り込みのテスト（合成データのみ）。"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from wrgd.cli import main
from wrgd.timeline import (
    cumulative_ascent,
    filter_period,
    load_timeline,
    parse_coordinate,
    parse_timeline,
    summarize,
    thin_segments,
)

ANDROID = {
    "semanticSegments": [
        {
            "startTime": "2026-01-01T09:00:00+09:00",
            "endTime": "2026-01-01T10:00:00+09:00",
            "timelinePath": [
                {"point": "35.0000°, 139.0000°", "time": "2026-01-01T09:00:00+09:00"},
                {"point": "35.0100°, 139.0000°", "time": "2026-01-01T09:30:00+09:00"},
                {"point": "35.0200°, 139.0000°", "time": "2026-01-01T10:00:00+09:00"},
            ],
        },
        {
            "startTime": "2026-01-01T10:00:00+09:00",
            "endTime": "2026-01-01T12:00:00+09:00",
            "visit": {
                "topCandidate": {
                    "placeId": "dummy",
                    "semanticType": "HOME",
                    "placeLocation": {"latLng": "35.0200°, 139.0000°"},
                }
            },
        },
        {
            "startTime": "2026-01-02T09:00:00+09:00",
            "endTime": "2026-01-02T09:30:00+09:00",
            "activity": {
                "start": {"latLng": "35.0200°, 139.0000°"},
                "end": {"latLng": "35.0300°, 139.0000°"},
                "distanceMeters": "1112",
                "topCandidate": {"type": "WALKING"},
            },
        },
    ],
    "rawSignals": [],
    "userLocationProfile": {"frequentPlaces": []},
}

IOS = [
    {
        "startTime": "2026-01-01T09:00:00+09:00",
        "endTime": "2026-01-01T10:00:00+09:00",
        "timelinePath": [
            {
                "point": "geo:35.0000,139.0000",
                "durationMinutesOffsetFromStartTime": "0",
            },
            {
                "point": "geo:35.0100,139.0000",
                "durationMinutesOffsetFromStartTime": "30",
            },
        ],
    }
]

RECORDS = {
    "locations": [
        {
            "latitudeE7": 350000000,
            "longitudeE7": 1390000000,
            "timestamp": "2026-01-01T00:00:00Z",
        },
        {
            "latitudeE7": 350100000,
            "longitudeE7": 1390000000,
            "timestampMs": "1767227400000",
        },
        # 符号なし32bitラップ（負の経度）
        {
            "latitudeE7": 350200000,
            "longitudeE7": 4294967296 - 1220000000,
            "timestamp": "2026-01-03T00:00:00Z",
        },
    ]
}

SEMANTIC = {
    "timelineObjects": [
        {
            "activitySegment": {
                "duration": {
                    "startTimestamp": "2026-01-01T00:00:00Z",
                    "endTimestamp": "2026-01-01T01:00:00Z",
                },
                "waypointPath": {
                    "waypoints": [
                        {"latE7": 350000000, "lngE7": 1390000000},
                        {"latE7": 350100000, "lngE7": 1390000000},
                    ]
                },
            }
        },
        {"placeVisit": {"location": {"name": "合成の場所"}}},
    ]
}


def test_android_format() -> None:
    data = parse_timeline(ANDROID)
    summary = summarize(data)
    assert "Android" in summary.format_name
    assert summary.segment_count == 2
    assert summary.visit_count == 1
    assert summary.active_days == 2
    assert summary.distance_m == pytest.approx(3336, rel=0.02)
    # 集計に地名・座標が含まれない
    assert "HOME" not in repr(summary)


def test_ios_format() -> None:
    data = parse_timeline(IOS)
    points = data.points
    assert len(points) == 2
    assert points[1].time is not None
    assert points[1].time.minute == 30


def test_records_format_with_unsigned_wrap() -> None:
    data = parse_timeline(RECORDS)
    summary = summarize(data)
    assert summary.point_count == 3
    assert summary.segment_count == 2  # 6時間超の空きで分割
    assert data.points[-1].longitude == pytest.approx(-122.0)


def test_semantic_format() -> None:
    data = parse_timeline(SEMANTIC)
    summary = summarize(data)
    assert summary.segment_count == 1
    assert summary.visit_count == 1
    assert summary.distance_m == pytest.approx(1112, rel=0.02)


def test_raw_signals_fallback() -> None:
    payload = {
        "semanticSegments": [],
        "rawSignals": [
            {
                "position": {
                    "LatLng": "35.0000°, 139.0000°",
                    "timestamp": "2026-01-01T00:00:00Z",
                }
            },
            {
                "position": {
                    "LatLng": "35.0100°, 139.0000°",
                    "timestamp": "2026-01-01T01:00:00Z",
                }
            },
        ],
    }
    data = parse_timeline(payload)
    assert summarize(data).point_count == 2


def test_unknown_format() -> None:
    with pytest.raises(ValueError, match="認識できません"):
        parse_timeline({"foo": []})
    with pytest.raises(ValueError, match="移動経路"):
        parse_timeline({"semanticSegments": [{"visit": {}}]})


def test_parse_coordinate() -> None:
    assert parse_coordinate("35.0°, 139.0°") == (35.0, 139.0)
    assert parse_coordinate("geo:35.0,139.0") == (35.0, 139.0)
    assert parse_coordinate({"latLng": "35.0°, 139.0°"}) == (35.0, 139.0)
    assert parse_coordinate({"latitude": "35.0", "longitude": "139.0"}) == (
        35.0,
        139.0,
    )
    assert parse_coordinate("0°, 0°") is None
    assert parse_coordinate("nonsense") is None
    assert parse_coordinate(None) is None


def test_filter_and_thin() -> None:
    data = parse_timeline(ANDROID)
    filtered = filter_period(
        data,
        datetime(2026, 1, 2, tzinfo=UTC),
        datetime(2026, 1, 2, 23, 59, tzinfo=UTC),
    )
    assert summarize(filtered).segment_count == 1
    thinned = thin_segments(data.segments, max_points=2)
    assert sum(len(segment) for segment in thinned) <= 4
    assert thin_segments(data.segments, max_points=100) == data.segments


def test_cumulative_ascent() -> None:
    ascent, descent = cumulative_ascent([0.0, 1.0, 10.0, 9.0, 0.0])
    assert ascent == pytest.approx(10.0)
    assert descent == pytest.approx(10.0)
    assert cumulative_ascent([]) == (0.0, 0.0)


def test_cli_timeline(tmp_path, monkeypatch, capsys) -> None:
    path = tmp_path / "Timeline.json"
    path.write_text(json.dumps(ANDROID), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["wrgd", "timeline", str(path)])
    main()
    out = capsys.readouterr().out
    assert "総距離" in out
    assert "プライバシー" in out
    assert "35.0" not in out  # 座標を表示しない

    monkeypatch.setattr(
        "sys.argv",
        ["wrgd", "timeline", str(path), "--from", "2026-01-02", "--to", "2026-01-02"],
    )
    main()
    out = capsys.readouterr().out
    assert "移動日数    : 1 日" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "timeline", str(tmp_path / "none.json")])
    main()
    assert "not found" in capsys.readouterr().out


def test_load_timeline_invalid_json(tmp_path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON"):
        load_timeline(path)


def test_parse_time_variants() -> None:
    from wrgd.timeline import parse_time

    assert parse_time(None) is None
    assert parse_time("not-a-date") is None
    assert parse_time(1767225600000) is not None
    assert parse_time("2026-01-01T00:00:00") is not None  # tzなしはUTC扱い
    assert parse_time(object()) is None


def test_skips_invalid_entries() -> None:
    payload = {
        "semanticSegments": [
            "junk",
            {"timelinePath": [{"point": "bad"}, {"point": "35.0°, 139.0°"}]},
            {"activity": {"start": {"latLng": "bad"}, "end": {}}},
            {"timelineMemory": {}},
        ]
    }
    data = parse_timeline(payload)
    assert data.skipped >= 3
    assert summarize(data).point_count == 1


def test_records_invalid_and_semantic_fallback() -> None:
    data = parse_timeline(
        {
            "locations": [
                "junk",
                {"latitudeE7": "x", "longitudeE7": 0},
                {"latitudeE7": 350000000, "longitudeE7": 1390000000},
            ]
        }
    )
    assert data.skipped == 2
    semantic = {
        "timelineObjects": [
            "junk",
            {
                "activitySegment": {
                    "duration": {},
                    "startLocation": {
                        "latitudeE7": 350000000,
                        "longitudeE7": 1390000000,
                    },
                    "endLocation": {"latitudeE7": 350100000, "longitudeE7": 1390000000},
                }
            },
            {"activitySegment": {"duration": {}}},
            {"unknown": {}},
        ]
    }
    data = parse_timeline(semantic)
    assert summarize(data).segment_count == 1
    assert data.skipped == 3


def test_cli_timeline_with_dem(tmp_path, monkeypatch, capsys) -> None:
    import wrgd.cli as cli

    class FakeLoader:
        source_label = "合成DEM"

        def __init__(self, cache) -> None:
            pass

        def prepare(self, coordinates) -> None:
            pass

        def get_elevation(self, lat: float, lon: float) -> float:
            return (lat - 35.0) * 1000.0

    monkeypatch.setattr(cli, "GSIDEMLoader", FakeLoader)
    path = tmp_path / "Timeline.json"
    path.write_text(json.dumps(ANDROID), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["wrgd", "timeline", str(path), "--dem", "gsi"])
    main()
    out = capsys.readouterr().out
    assert "累積登り" in out
    assert "国土地理院のサーバーへ送られます" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "timeline", str(path), "--from", "bad"])
    main()
    assert "YYYY-MM-DD" in capsys.readouterr().out

    monkeypatch.setattr(
        "sys.argv",
        ["wrgd", "timeline", str(path), "--from", "2030-01-01"],
    )
    main()
    assert "ありませんでした" in capsys.readouterr().out
