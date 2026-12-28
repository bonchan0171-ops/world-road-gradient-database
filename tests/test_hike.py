"""ハイカー向け「山の記録」解析のテスト。"""

import pytest

from wrgd.analysis.hike import (
    analyze_hike,
    estimate_course_time_hours,
    format_course_time,
)
from wrgd.road.segment import RoadSegment
from wrgd.visualization.share_card import build_share_card_svg


def _segment(elevations: list[float], spacing_m: float = 100.0) -> RoadSegment:
    """等間隔の合成ルートを作る。"""
    coordinates = [(35.0 + 0.001 * i, 137.0) for i in range(len(elevations))]
    distances = [spacing_m] * (len(elevations) - 1)
    gradients = [
        (elevations[i + 1] - elevations[i]) / spacing_m * 100
        for i in range(len(elevations) - 1)
    ]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=gradients,
    )


def _mountain() -> RoadSegment:
    """登って下る山ルート（標高100m→700m→200m、急登あり）。"""
    # 100m間隔。ゆるい登りのあと18%の急登、山頂から下山する。
    elevations = [100.0 + 10.0 * i for i in range(11)]  # 100→200m（10%）
    elevations += [200.0 + 18.0 * i for i in range(1, 11)]  # 218→380m（18%）
    elevations += [380.0 + 32.0 * i for i in range(1, 11)]  # 412→700m（32%）
    elevations += [700.0 - 50.0 * i for i in range(1, 11)]  # 650→200m
    return _segment(elevations)


def test_summit_detected_when_climbing_then_descending() -> None:
    """登って下る形では登頂と判定され、標高と位置が出る。"""
    hike = analyze_hike(_mountain())
    assert hike.summit_reached is True
    assert hike.summit_elevation_m == 700.0
    assert hike.summit_distance_m == 3000.0
    assert hike.highest_elevation_m == 700.0
    assert hike.lowest_elevation_m == 100.0
    assert hike.ascent_m == 600.0
    assert hike.descent_m == 500.0
    assert hike.distance_m == 4000.0


def test_no_summit_when_route_only_climbs() -> None:
    """登りっぱなし（最高点が最後）では登頂と判定しない。"""
    hike = analyze_hike(_segment([100.0 + 20.0 * i for i in range(21)]))
    assert hike.summit_reached is False
    assert hike.highest_elevation_m == 500.0


def test_no_summit_for_small_hill() -> None:
    """登りが100m未満の小さな丘では登頂と判定しない。"""
    hike = analyze_hike(_segment([100.0, 130.0, 160.0, 130.0, 100.0]))
    assert hike.summit_reached is False


def test_steepest_and_steep_sections() -> None:
    """一番キツい登りと急登区間（平均15%以上）が検出される。"""
    hike = analyze_hike(_mountain())
    assert hike.steepest_section is not None
    # 32%区間の窓が一番キツい
    assert hike.steepest_section.average_gradient_pct == pytest.approx(32.0)
    assert hike.steep_sections
    for section in hike.steep_sections:
        assert section.average_gradient_pct >= 15.0
        assert section.distance_m >= 300.0


def test_course_time_estimate() -> None:
    """コースタイムは平地4km/h＋登り300mごとに1時間の概算。"""
    assert estimate_course_time_hours(4000.0, 0.0) == pytest.approx(1.0)
    assert estimate_course_time_hours(4000.0, 300.0) == pytest.approx(2.0)
    hike = analyze_hike(_mountain())
    # 4km / 4km/h = 1時間、登り600m / 300m = 2時間
    assert hike.course_time_hours == pytest.approx(3.0)
    assert format_course_time(3.0) == "約3時間"
    assert format_course_time(3.5) == "約3時間30分"
    assert format_course_time(0.5) == "約30分"


def test_height_conversions() -> None:
    """登った高さの富士山・東京タワー換算。"""
    hike = analyze_hike(_mountain())
    assert hike.tokyo_tower_count == pytest.approx(600.0 / 333.0)
    assert hike.fuji_count == pytest.approx(600.0 / 3776.0)


def test_hike_requires_two_points() -> None:
    segment = RoadSegment(coordinates=[(35.0, 137.0)], elevations=[100.0])
    with pytest.raises(ValueError, match="at least 2 points"):
        analyze_hike(segment)


def test_hike_share_card() -> None:
    """山仕様のシェアカードに登頂バッジと山向け項目が入る。"""
    svg = build_share_card_svg(_mountain(), "テスト山", mode="hike")
    assert "山の記録" in svg
    assert "標高700m 登頂！" in svg
    assert "山頂 700 m" in svg
    assert "斜め上から見た山の形" in svg
    for label in (
        "距離",
        "登った高さ",
        "下った高さ",
        "最高点",
        "一番キツい登り",
        "コースタイム目安",
    ):
        assert label in svg
    assert "約3.0時間" in svg
    # 峠・コーナー向けの項目は出ない
    assert "コーナー" not in svg
    assert "ヘアピン" not in svg
    assert "峠を制覇" not in svg
