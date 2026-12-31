"""年間ふりかえり（wrgd.recap と wrgd recap CLI）のテスト。"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

from wrgd.cli import main
from wrgd.recap import (
    build_recap,
    city_distance_label,
    load_activity,
    parse_gpx_activity,
    pick_titles,
)


def _gpx(points: list[tuple[float, float, float | None, str | None]]) -> str:
    """(緯度, 経度, 標高, 時刻) の列からGPX文字列を作る。"""
    items = []
    for lat, lon, ele, time in points:
        inner = ""
        if ele is not None:
            inner += f"<ele>{ele}</ele>"
        if time is not None:
            inner += f"<time>{time}</time>"
        items.append(f'<trkpt lat="{lat}" lon="{lon}">{inner}</trkpt>')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<gpx version="1.1" creator="test" '
        'xmlns="http://www.topografix.com/GPX/1/1">'
        f"<trk><trkseg>{''.join(items)}</trkseg></trk></gpx>"
    )


def _climb_points() -> list[tuple[float, float, float | None, str | None]]:
    """北へ約1km進みながら100m登る合成ルート（2026年5月）。"""
    points = []
    for index in range(11):
        points.append(
            (
                35.0 + index * 0.0009,  # 約100m間隔
                137.0,
                100.0 + index * 10.0,
                f"2026-05-01T0{index // 6}:{(index % 6) * 10:02d}:00Z",
            )
        )
    return points


def _hairpin_points() -> list[tuple[float, float, float | None, str | None]]:
    """北へ進んで折り返す合成ルート（ヘアピン1個、2026年6月）。"""
    points: list[tuple[float, float, float | None, str | None]] = []
    for index in range(11):  # 北へ約500m
        points.append((35.0 + index * 0.00045, 137.0, 200.0, "2026-06-01T01:00:00Z"))
    for index in range(1, 11):  # 少し東へずれて南へ戻る
        points.append(
            (
                35.0045 - index * 0.00045,
                137.0002,
                200.0,
                "2026-06-01T02:00:00Z",
            )
        )
    return points


def test_parse_gpx_activity_reads_ele_time_and_segments() -> None:
    activity = parse_gpx_activity(_gpx(_climb_points()), source_name="a.gpx")
    assert activity.kind == "gpx"
    assert len(activity.segments) == 1
    first = activity.segments[0][0]
    assert first.elevation_m == 100.0
    assert first.time is not None


def test_parse_gpx_activity_rejects_broken_xml() -> None:
    with pytest.raises(ValueError):
        parse_gpx_activity("<gpx><trk>")


def test_parse_gpx_activity_rejects_empty() -> None:
    with pytest.raises(ValueError):
        parse_gpx_activity('<gpx xmlns="http://www.topografix.com/GPX/1/1"></gpx>')


def test_build_recap_aggregates_gpx() -> None:
    activities = [
        parse_gpx_activity(_gpx(_climb_points())),
        parse_gpx_activity(_gpx(_hairpin_points())),
    ]
    recap = build_recap(activities, year=2026)
    assert recap.file_count == 2
    assert recap.gpx_file_count == 2
    assert recap.active_days == 2
    assert recap.distance_m == pytest.approx(2000.0, rel=0.1)
    assert recap.ascent_m == pytest.approx(100.0, abs=1.0)
    assert recap.highest_m == 200.0
    # 約300m窓で30m登るので約10%。
    assert recap.steepest_gradient_percent == pytest.approx(10.0, abs=1.5)
    assert recap.hairpin_count >= 1
    assert recap.corner_count >= recap.hairpin_count
    months = {month.month: month for month in recap.months}
    assert months[5].ascent_m == pytest.approx(100.0, abs=1.0)
    assert months[6].active_days == 1


def test_build_recap_year_filter_excludes_other_years_and_timeless() -> None:
    points = _climb_points() + [
        (35.02, 137.0, 300.0, "2025-05-01T01:00:00Z"),
        (35.03, 137.0, 300.0, None),
    ]
    recap = build_recap([parse_gpx_activity(_gpx(points))], year=2026)
    assert recap.timeless_points == 1
    assert recap.highest_m == 200.0


def test_build_recap_uses_jst_for_day_attribution() -> None:
    # UTC 2025-12-31 16:00 は日本時間 2026-01-01 01:00。
    points = [
        (35.0, 137.0, 100.0, "2025-12-31T16:00:00Z"),
        (35.001, 137.0, 110.0, "2025-12-31T16:10:00Z"),
    ]
    recap = build_recap([parse_gpx_activity(_gpx(points))], year=2026)
    assert recap.active_days == 1
    assert recap.months[0].month == 1


def test_build_recap_timeline_has_no_elevation(tmp_path: Path) -> None:
    payload = {
        "semanticSegments": [
            {
                "startTime": "2026-03-01T00:00:00Z",
                "endTime": "2026-03-01T01:00:00Z",
                "timelinePath": [
                    {"point": "35.0°, 137.0°", "time": "2026-03-01T00:00:00Z"},
                    {"point": "35.01°, 137.0°", "time": "2026-03-01T01:00:00Z"},
                ],
            }
        ]
    }
    path = tmp_path / "Timeline.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    recap = build_recap([load_activity(path)], year=2026)
    assert recap.gpx_file_count == 0
    assert recap.has_elevation is False
    assert recap.distance_m == pytest.approx(1112.0, rel=0.05)
    assert recap.corner_count == 0


def test_build_recap_elevation_fn_fills_missing() -> None:
    points = [
        (35.0, 137.0, None, "2026-04-01T00:00:00Z"),
        (35.005, 137.0, None, "2026-04-01T01:00:00Z"),
    ]
    recap = build_recap(
        [parse_gpx_activity(_gpx(points))],
        year=2026,
        elevation_fn=lambda lat, lon: 500.0 if lat > 35.002 else 400.0,
    )
    assert recap.has_elevation is True
    assert recap.ascent_m == pytest.approx(100.0)
    assert recap.highest_m == 500.0


def test_city_distance_label() -> None:
    assert city_distance_label(10.0) is None
    assert city_distance_label(40.0) == "東京〜横浜くらい"
    assert city_distance_label(360.0) == "東京〜名古屋くらい"
    assert city_distance_label(3000.0) == "東京〜福岡くらい"


def test_pick_titles() -> None:
    titles = pick_titles(ascent_m=3776.0 * 5, distance_m=1_200_000.0, hairpin_count=150)
    assert titles == ("富士山5個分の登り人", "1,000kmの旅人", "ヘアピン好き")
    assert pick_titles(0.0, 0.0, 0) == ()


def test_load_activity_rejects_unknown_suffix(tmp_path: Path) -> None:
    path = tmp_path / "memo.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError):
        load_activity(path)


def test_cli_recap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    gpx_path = tmp_path / "ride.gpx"
    gpx_path.write_text(_gpx(_climb_points()), encoding="utf-8")
    timeline_path = tmp_path / "Timeline.json"
    timeline_path.write_text(
        json.dumps(
            {
                "semanticSegments": [
                    {
                        "startTime": "2026-03-01T00:00:00Z",
                        "timelinePath": [
                            {
                                "point": "35.0°, 137.0°",
                                "time": "2026-03-01T00:00:00Z",
                            },
                            {
                                "point": "35.01°, 137.0°",
                                "time": "2026-03-01T01:00:00Z",
                            },
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["wrgd", "recap", str(gpx_path), str(timeline_path), "--year", "2026"],
    )
    main()
    output = capsys.readouterr().out
    assert "2026年のふりかえり" in output
    assert "活動日数" in output
    assert "累積登り" in output
    assert "富士山" in output
    assert "月別内訳" in output
    assert "プライバシー" in output
    # 座標が表示されないこと。
    assert "35.0" not in output


def test_cli_recap_missing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["wrgd", "recap", str(tmp_path / "none.gpx"), "--year", "2026"]
    )
    main()
    assert "file not found" in capsys.readouterr().out


def test_distance_uses_haversine_scale() -> None:
    # 緯度0.01度は約1,112m。
    points = [
        (35.0, 137.0, 0.0, "2026-01-01T00:00:00Z"),
        (35.01, 137.0, 0.0, "2026-01-01T01:00:00Z"),
    ]
    recap = build_recap([parse_gpx_activity(_gpx(points))], year=2026)
    assert recap.distance_m == pytest.approx(0.01 * math.pi / 180 * 6_371_000, rel=0.01)
